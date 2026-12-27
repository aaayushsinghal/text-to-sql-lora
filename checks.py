"""Checks what the SQL returns: the same thing counted or listed twice, or an ID where a name exists.

The checks only look at the main SELECT and stay silent when something isn't clear.
"""

import re

from relationships import NOT_ALIASES, singulars, words_of


def main_select(sql, tables):
    """Split the main SELECT. Return None for anything unusual, such as WITH."""
    words, depth, marked = words_of(sql), 0, []
    for word in words:
        depth -= word[1] == ")" and word[0] == "other"
        marked.append((*word, depth))
        depth += word[1] == "(" and word[0] == "other"
    if not marked or marked[0][:2] != ("name", "select"):
        return None
    top = [(kind, word, i) for i, (kind, word, d) in enumerate(marked) if d == 0]
    starts = {}
    for kind, word, i in top:
        if kind == "name":
            starts.setdefault(word, i)
    if "from" not in starts:
        return None
    columns = {t.lower(): {c.lower() for c, _ in cs} for t, cs in tables.items()}
    aliases, joined = {}, []
    for n, (kind, word, i) in enumerate(top):
        if kind == "name" and word in columns and i > starts["from"] and top[n - 1][1] in ("from", "join", ","):
            joined.append(word)
            aliases[word] = word
            after = top[n + 1 :]
            if after and after[0][:2] == ("name", "as"):
                after = after[1:]
            if after and after[0][0] == "name" and after[0][1] not in NOT_ALIASES:
                aliases[after[0][1]] = word
    items, item = [], []
    distinct = words[1:2] == [("name", "distinct")]
    for kind, word, d in marked[1 + distinct : starts["from"]]:
        if word == "," and d == 0:
            items.append(item)
            item = []
        else:
            item.append((kind, word))
    items.append(item)
    return {"items": items, "distinct": distinct, "joined": joined, "aliases": aliases, "columns": columns, "words": {w for k, w, _ in top if k == "name"}, "all": {w for k, w in words if k == "name"}}


def plain_column(item, select):
    """Return (table, column) if the item is just a column, otherwise None."""
    if len(item) >= 2 and item[-2] == ("name", "as"):
        item = item[:-2]
    if len(item) == 3 and item[1][1] == "." and item[0][0] == item[2][0] == "name":
        table = select["aliases"].get(item[0][1])
        return (table, item[2][1]) if table and item[2][1] in select["columns"][table] else None
    if len(item) == 1 and item[0][0] == "name":
        owners = [t for t in dict.fromkeys(select["joined"]) if item[0][1] in select["columns"][t]]
        return (owners[0], item[0][1]) if owners else None
    return None


def shows_id(question, sql, schema):
    """The answer shows an ID, the question didn't ask for one, and the table has names."""
    if re.search(r"\b(ids?|identifiers?|numbers?|codes?|keys?)\b", question, re.I):
        return ""
    select = main_select(sql, schema.tables)
    if not select:
        return ""
    names = {t.lower(): (t, label) for t, label in schema.labels.items() if label}
    keys = {}
    for t, c, o, k in schema.links:
        keys[t.lower(), c.lower()] = keys[o.lower(), k.lower()] = o.lower()
    shown = [plain_column(item, select) for item in select["items"]]
    named = {word for item in select["items"] for _, word in item}
    for column in shown:
        owner = keys.get(column)
        # The key of a table that only connects others, such as harvest_id, has no name to show.
        if owner in names and not {c.lower() for c in names[owner][1]} & named:
            table, label = names[owner]
            return f"The answer shows {column[1]}, but people want to read {' and '.join(f'{table}.{c}' for c in label)}. Select that instead of the ID."
    return ""


def counted_thing(question, schema):
    """For 'How many patients ...', return ('table', patients) or ('column', city)."""
    found = re.search(r"\b(?:how many|number of|count (?:of )?(?:the |all )?)\s*((?:[\w-]+\s*){1,4})", question, re.I)
    if not found:
        return None
    words = found[1].lower().replace("-", " ").split()
    tables = {s: t for t in schema.tables for s in (*singulars(t), t.lower())}
    columns = {c.lower().replace("_", " "): (t, c) for t, cs in schema.tables.items() for c, _ in cs}
    skip = {"different", "unique", "distinct", "separate"}
    words = [w for w in words if w not in skip][:3]
    for i in range(len(words)):
        for size in (2, 1):
            phrase = " ".join(words[i : i + size])
            if len(words[i : i + size]) < size:
                continue
            for one in singulars(phrase) - {phrase}:  # only plurals: "how many cities", not "how many city jobs"
                if one.replace(" ", "_") in tables:
                    return "table", tables[one.replace(" ", "_")].lower()
                if one in columns:
                    return "column", columns[one][1].lower()
        if words[i] in ("in", "of", "from", "with", "are", "is", "have", "has", "did", "do", "does", "were", "was", "that", "who", "a", "an", "the"):
            return None
    return None


def repeats_in_count(question, sql, schema):
    """COUNT(*) counts rows, so after a join the same patient can be counted many times."""
    select = main_select(sql, schema.tables)
    thing = counted_thing(question, schema)
    if not select or not thing or select["words"] & {"group", "union", "intersect", "except"} or len(select["items"]) != 1:
        return ""
    item = [word for _, word in select["items"][0]]
    if item[:2] != ["count", "("] or "distinct" in item or not select["joined"]:
        return ""
    kind, name = thing
    if kind == "table":
        links = [(t.lower(), c, o.lower(), k) for t, c, o, k in schema.links]
        many, grew = set(), True  # tables that can have several rows for one of these
        while grew:
            more = {t for t, _, o, _ in links if o in many | {name}} - many
            many, grew = many | more, bool(more)
        many.discard(name)
        if not many & set(select["joined"]):
            return ""
        if name in select["joined"]:
            key = next(k for _, _, o, k in links if o == name)
            alias = next(a for a, t in reversed(select["aliases"].items()) if t == name)
        else:
            direct = [(t, c) for t, c, o, _ in links if o == name and t in select["joined"]]
            if not direct:
                return ""
            alias, key = next(a for a, t in reversed(select["aliases"].items()) if t == direct[0][0]), direct[0][1]
        target = f"{alias}.{key}"
    else:
        if not any(name in select["columns"][t] for t in select["joined"]):
            return ""
        target = name
    return f"It counts rows, so the same one is counted several times. Use COUNT(DISTINCT {target})."


def repeated_rows(question, sql, result):
    """A list of names or titles has the same row more than once after a join."""
    select = main_select(sql, {})
    if not select or select["distinct"] or select["words"] & {"group", "union", "intersect", "except"}:
        return ""
    if not re.match(r"\W*(which|who|what are the names|list the names|give (me )?the (names|titles))\b", question, re.I):
        return ""
    if "join" not in select["words"] or re.search(r"\b(every|each) (visit|time|record)\b", question, re.I):
        return ""
    rows = result[1]
    if len(rows) == len(set(rows)):
        return ""
    return "The same row appears more than once. Use SELECT DISTINCT."
