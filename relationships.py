"""Finds how tables link, and checks that SQL joins them the right way.

Links that the database declares are always used. Others are worked out from the names
(visits.patient_id -> patients.id, or farm_id in two tables) and confirmed with the values.
"""

import re
from collections import deque

from database import DatabaseError

KEY_NAME = re.compile(r"(?:^|_)(?:id|code|key|no|number|isbn)$|[a-z](?:ID|Id|Code|No)$", re.I)
SAMPLE = 2000  # values compared when confirming a link
ENOUGH = 0.9  # share of them that must exist in the other table


def quoted(name):
    """Quote a name for use in SQL."""
    return '"' + name.replace('"', '""') + '"'


def singulars(table):
    """patients -> patient, cities -> city, buses -> bus."""
    name = table.lower()
    forms = {name}
    if name.endswith("ies"):
        forms.add(name[:-3] + "y")
    if name.endswith("es"):
        forms.add(name[:-2])
    if name.endswith("s"):
        forms.add(name[:-1])
    return forms


def names_table(column, table):
    """True if a column such as patient_id or home_team_id is named after the table."""
    found = re.fullmatch(r"(.+?)_?(?:id|code|key|no|number)", column.lower())
    return bool(found) and any(found[1] == s or found[1].endswith("_" + s) for s in singulars(table))


def find_links(db, tables, keys, declared):
    """Return [(table, column, other table, other column), ...], where the last one is the key."""
    links = list(declared)
    known = {(t.lower(), c.lower()) for t, c, _, _ in declared}
    unique = {}

    def is_key(table, column):
        if keys.get(table) == [column]:
            return True
        if (table, column) not in unique:
            t, c = quoted(table), quoted(column)
            try:
                rows, different = db.read(f"SELECT COUNT(*), COUNT(DISTINCT {c}) FROM {t}")[0]
                unique[table, column] = rows == different
            except DatabaseError:
                unique[table, column] = False
        return unique[table, column]

    def values_match(table, column, other, target):
        t, c, o, k = map(quoted, (table, column, other, target))
        try:
            total, found = db.read(
                f"SELECT COUNT(*), SUM(v IN (SELECT {k} FROM {o})) FROM "
                f"(SELECT DISTINCT {c} AS v FROM {t} WHERE {c} IS NOT NULL LIMIT {SAMPLE})"
            )[0]
        except DatabaseError:
            return False
        return total == 0 or found >= ENOUGH * total

    for table, columns in tables.items():
        for column, _ in columns:
            if (table.lower(), column.lower()) in known or not KEY_NAME.search(column) or names_table(column, table):
                continue
            options = []
            for other, others in tables.items():
                if other == table:
                    continue
                for target, _ in others:
                    same = target.lower() == column.lower() != "id"
                    named = names_table(column, other)
                    if same or (named and target.lower() in ("id", "code", "key")):
                        options.append((not named, other, target))  # tables named in the column come first
            options = [o for o in sorted(options) if is_key(o[1], o[2]) and values_match(table, column, o[1], o[2])]
            best = [o for o in options if o[0] == options[0][0]]
            if len(best) == 1:  # with several equally good choices, don't guess
                links.append((table, column, best[0][1], best[0][2]))
    return links


def path(links, start, end):
    """Return the shortest chain of links between two tables, or an empty list."""
    start, end = start.lower(), end.lower()
    queue, seen = deque([(start, [])]), {start}
    while queue:
        table, chain = queue.popleft()
        if table == end:
            return chain
        for link in links:
            a, b = link[0].lower(), link[2].lower()
            for here, there in ((a, b), (b, a)):
                if here == table and there not in seen:
                    seen.add(there)
                    queue.append((there, [*chain, link]))
    return []


def words_of(sql):
    """Split SQL into words. Names are ("name", text), everything else is ("other", text)."""
    found = []
    for m in re.finditer(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'|\"((?:[^\"]|\"\")*)\"|`([^`]*)`|\[([^\]]*)\]|([A-Za-z_]\w*)|\d[\w.]*|[<>!=]=|<>|\S", sql, re.S):
        if m[0].startswith(("--", "/*")):
            continue
        name = next((g for g in m.groups() if g is not None), None)
        found.append(("name", name.lower()) if name is not None else ("other", m[0]))
    return found


NOT_ALIASES = set("on using where join inner left right full outer cross natural group order having limit union intersect except as and or select from window".split())


def wrong_joins(sql, tables, links):
    """Return the pairs of columns that the SQL matches although they mean different things.

    Only pairs where both columns have a known link are judged. Anything unclear is accepted.
    """
    columns = {t.lower(): {c.lower() for c, _ in cs} for t, cs in tables.items()}
    group = {}

    def root(x):
        while group.setdefault(x, x) != x:
            x = group[x]
        return x

    for t, c, o, k in links:
        group[root((t.lower(), c.lower()))] = root((o.lower(), k.lower()))
    linked = set(group)
    words = words_of(sql)
    value = lambda i: words[i] if 0 <= i < len(words) else ("other", "")

    # Which tables does each alias stand for?
    aliases, used = {}, []
    for i, (kind, word) in enumerate(words):
        if kind == "name" and word in columns and value(i - 1)[1] in ("from", "join", ",") and value(i + 1)[1] != ".":
            after = i + 2 if value(i + 1) == ("name", "as") else i + 1
            aliases.setdefault(word, set()).add(word)
            used.append(word)
            if value(after)[0] == "name" and value(after)[1] not in NOT_ALIASES:
                aliases.setdefault(value(after)[1], set()).add(word)

    def meaning(alias, column, choices):
        """Return the real columns this could be, or an empty set if that isn't clear."""
        if alias is not None:
            choices = aliases.get(alias, ())
        return {(t, column) for t in choices if column in columns[t]}

    def column_at(i):
        """Read name or alias.name that starts at i. Return (alias, column, next position)."""
        if value(i)[0] != "name":
            return None
        if value(i + 1)[1] == "." and value(i + 2)[0] == "name":
            return value(i)[1], value(i + 2)[1], i + 3
        return None, value(i)[1], i + 1

    wrong = []

    def compare(left, right):
        if not left or not right or not left <= linked or not right <= linked:
            return
        same_name = {c for _, c in left} == {c for _, c in right} != {"id"}
        if not same_name and not any(root(a) == root(b) for a in left for b in right):
            wrong.append((min(left), min(right)))

    i = 0
    while i < len(words):
        first = None if value(i - 1)[1] == "." else column_at(i)
        if first:
            alias, column, after = first
            if value(after)[1] in ("=", "=="):
                second = column_at(after + 1)
                # "= SUM(x)" is not a column, and neither is part of a calculation
                if second and value(second[2])[1] not in ("(", "+", "-", "*", "/") and value(i - 1)[1] not in ("+", "-", "*", "/"):
                    compare(meaning(alias, column, used), meaning(second[0], second[1], used))
            inside = after + 1 if value(after) == ("name", "not") else after
            if value(inside) == ("name", "in") and value(inside + 1)[1] == "(" and value(inside + 2) == ("name", "select"):
                j = inside + 3 + (value(inside + 3) == ("name", "distinct"))
                second = column_at(j)
                if second and value(second[2]) == ("name", "from") and value(second[2] + 1)[1] in columns:
                    # The inner column comes from the inner tables, the outer one from the others.
                    single = value(second[2] + 2)[1] not in ("join", "inner", "left", ",") and value(second[2] + 3)[1] != "join"
                    source = {value(second[2] + 1)[1]} if single else used
                    compare(meaning(alias, column, used), meaning(second[0], second[1], source))
        i += 1
    return list(dict.fromkeys(wrong))


def advice(wrong, links):
    """Explain wrong joins and give the right links."""
    lines, needed = [], []
    for (t1, c1), (t2, c2) in wrong:
        lines.append(f"{t1}.{c1} and {t2}.{c2} are different things and must not be matched.")
        needed += path(links, t1, t2)
    if needed:
        lines.append("Use these links: " + ", ".join(f"{t}.{c} = {o}.{k}" for t, c, o, k in dict.fromkeys(needed)) + ".")
    return " ".join(lines)
