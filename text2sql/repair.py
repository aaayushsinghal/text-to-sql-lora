"""Conservative, schema-based corrections. No reference answers or example IDs."""

import re
from difflib import SequenceMatcher

from sqlglot import exp

from .executor import SQLRejected, check_sql, execute_sql, validate_sql
from .schema import quote


def _columns(schema, table):
    return {c["name"].lower() for c in schema[table]["columns"]}


def _sources(tree, schema):
    """Restrict automatic edits to a single SELECT scope over real tables."""
    if (
        not isinstance(tree, exp.Select)
        or tree.find(exp.Subquery, exp.With) is not None
        or any(node is not tree for node in tree.find_all(exp.Select))
    ):
        return {}
    names = {name.lower(): name for name in schema}
    sources = {}
    for table in tree.find_all(exp.Table):
        name = names.get(table.name.lower())
        alias = table.alias_or_name.lower()
        if not name or alias in sources or table.db or table.catalog:
            return {}
        sources[alias] = name
    return sources


def _edges(sources, schema, target):
    for alias, table in sources.items():
        for source, dest, reverse in ((table, target, False), (target, table, True)):
            for fk in schema[source]["foreign_keys"]:
                if fk["table"].lower() != dest.lower() or not fk["to"]:
                    continue
                left, right = fk["from"], fk["to"]
                if reverse:
                    left, right = right, left
                yield alias, left, right


def _identifier_edit(tree, schema, error):
    """Fix one table spelling, a wrong alias, or one unambiguous FK hop."""
    missing = error.rsplit(": ", 1)[-1].lower()
    if "no such table:" in error:
        matches = [
            name
            for name in schema
            if SequenceMatcher(None, missing, name.lower()).ratio() >= 0.9
        ]
        if len(matches) != 1:
            return
        for table in tree.find_all(exp.Table):
            if table.name.lower() == missing and not table.db:
                table.set("this", exp.to_identifier(matches[0], quoted=True))
                return "table spelling"
        return

    sources = _sources(tree, schema)
    if not sources or "no such column:" not in error:
        return
    alias, _, name = missing.rpartition(".")
    affected = [
        c
        for c in tree.find_all(exp.Column)
        if c.name.lower() == name and c.table.lower() == alias
    ]
    if not affected or any(c.find_ancestor(exp.Join) for c in affected):
        return
    owners = [a for a, t in sources.items() if name in _columns(schema, t)]
    if len(owners) == 1 and alias:
        # A second copy of the same field often hides a missing table.
        if any(
            c.name.lower() == name and c.table.lower() == owners[0]
            for c in tree.expressions
            if isinstance(c, exp.Column)
        ):
            return
        for col in affected:
            col.set("table", exp.to_identifier(owners[0], quoted=True))
        return "column alias"
    targets = [t for t in schema if name in _columns(schema, t)]
    if owners or len(targets) != 1 or targets[0].lower() in sources:
        return
    target = targets[0]
    edges = list(_edges(sources, schema, target))
    if len(edges) != 1 or any(
        j.side or j.args.get("using") for j in tree.args.get("joins", [])
    ):
        return
    anchor, left, right = edges[0]
    # Preserve existing bindings when both tables contain identifier columns.
    for col in tree.find_all(exp.Column):
        if not col.table and col.name.lower() in _columns(schema, target):
            existing = [
                a for a, t in sources.items() if col.name.lower() in _columns(schema, t)
            ]
            if len(existing) == 1:
                col.set("table", exp.to_identifier(existing[0], quoted=True))
    for col in affected:
        col.set("table", exp.to_identifier(target, quoted=True))
    condition = exp.column(left, table=anchor, quoted=True).eq(
        exp.column(right, table=target, quoted=True)
    )
    tree.join(exp.to_table(quote(target), dialect="sqlite"), on=condition, copy=False)
    return "foreign-key join"


def _case_edit(tree, schema, path):
    """Resolve a text equality only if SQLite has one distinct case variant."""
    sources = _sources(tree, schema)
    if not sources:
        return False
    changed = False
    for comparison in list(tree.find_all(exp.EQ))[:6]:
        if not comparison.find_ancestor(exp.Where):
            continue
        col, value = comparison.left, comparison.right
        if not isinstance(col, exp.Column):
            continue
        if isinstance(value, exp.Literal) and value.is_string:
            literal = value.this
        elif (
            isinstance(value, exp.Column)
            and not value.table
            and value.this.args.get("quoted")
            and not any(
                value.name.lower() in _columns(schema, t) for t in sources.values()
            )
        ):
            # SQLite also accepts double-quoted strings when no such field exists.
            literal = value.name
        else:
            continue
        owners = [
            t
            for a, t in sources.items()
            if (not col.table or a == col.table.lower())
            and col.name.lower() in _columns(schema, t)
        ]
        if len(owners) != 1 or not literal.isascii() or len(literal) > 100:
            continue
        field = quote(col.name)
        lookup = (
            f"SELECT DISTINCT {field} COLLATE BINARY FROM {quote(owners[0])} "
            f"WHERE {field} = ? COLLATE NOCASE LIMIT 2"
        )
        rows = execute_sql(
            path, lookup, timeout=0.1, max_rows=2, parameters=(literal,)
        ).rows
        if (
            len(rows) == 1
            and isinstance(rows[0][0], str)
            and rows[0][0] != literal
            and rows[0][0].lower() == literal.lower()
        ):
            comparison.set("expression", exp.Literal.string(rows[0][0]))
            changed = True
    return changed


def repair_sql(path, schema, sql, *, match_case=True):
    """Only return a changed query if it passes the original read-only guard and SQLite planner."""
    original = sql
    actions = []
    try:
        for _ in range(3):
            try:
                check_sql(path, sql)
                break
            except SQLRejected as exc:
                tree = validate_sql(sql)
                edit = _identifier_edit(tree, schema, str(exc))
                if not edit:
                    return original, []
                sql = tree.sql(dialect="sqlite")
                actions.append(edit)
        if len(actions) == 3:
            check_sql(path, sql)
        if match_case and re.search(r"\bwhere\b", sql, re.IGNORECASE):
            tree = validate_sql(sql)
            if _case_edit(tree, schema, path):
                sql = tree.sql(dialect="sqlite")
                check_sql(path, sql)
                actions.append("value capitalization")
    except SQLRejected:
        return original, []
    return sql, actions


def retry_invalid(model, path, schema, question, sql):
    """Give Qwen one more try only when SQLite cannot resolve a name."""
    try:
        check_sql(path, sql)
        return sql, []
    except SQLRejected as exc:
        error = str(exc)
    if not any(
        msg in error
        for msg in ("no such column:", "no such table:", "ambiguous column name:")
    ):
        return sql, []
    missing = error.rsplit(": ", 1)[-1].split(".")[-1]
    hints = [
        f"{name}.{col['name']}"
        for name, info in schema.items()
        for col in info["columns"]
        if col["name"].lower() == missing.lower()
    ]
    instruction = (
        "A previous query failed. Write a new SQLite SELECT using the exact table and column names. "
        "Check the table that owns each column. Follow foreign keys when joining tables.\n"
        f"SQLite error: {error[:200]}\nMatching columns: {', '.join(hints[:12])}\n"
        f"Question: {question}"
    )
    try:
        retry = model.predict(instruction, schema)
        retry, edits = repair_sql(path, schema, retry)
        check_sql(path, retry)
    except (ValueError, RuntimeError):
        return sql, []
    return retry, ["model retry", *edits]


def improve_prediction(model, path, schema, question, sql):
    """Work only on generated SQL. Never receive the validation reference."""
    fixed, actions = repair_sql(path, schema, sql)
    final, extra = retry_invalid(model, path, schema, question, fixed)
    return final, actions + extra
