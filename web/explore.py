"""Looks at any connected database and works out what is worth showing: the dashboard, the
description on the Data page and the suggested questions. Nothing here is written for one database.
"""

import re
from dataclasses import dataclass, field

from database import DatabaseError
from relationships import KEY_NAME, quoted, singulars
from web.results import TIME, heading, number, period, plain, shown

SAMPLE = 3000
VERSION = 1  # raise this when the tiles change, so saved ones are made again
VALUABLE = re.compile(r"salary|pay|wage|price|amount|cost|revenue|income|sales|total|profit|fee|age|experience|quantity|qty|rating|score|size|hours|minutes|duration|weight|balance", re.I)
MONEY = re.compile(r"salary|pay|wage|price|amount|cost|revenue|income|sales|total|profit|fee", re.I)
NOT_A_MEASURE = re.compile(r"latitude|longitude|\blat\b|\blon\b|\blng\b|zip|postal|pincode|phone|year|month|day|week", re.I)
PRIVATE = re.compile(r"phone|email|e_mail|password|passwd|token|secret|address|ssn|aadhaar|pan_no|card_n|account_n|contact_person", re.I)


@dataclass
class Column:
    name: str
    type: str
    role: str  # key, date, number, yes_no, group (few values), name (many values), text (long)
    examples: list = field(default_factory=list)
    different: int = 0


@dataclass
class Table:
    name: str
    rows: int
    columns: list

    def of(self, *roles):
        return [c for c in self.columns if c.role in roles]


def study(db, schema):
    """Look at a sample of each table and work out what its columns are."""
    keys = {(t.lower(), c.lower()) for link in schema.links for t, c in (link[:2], link[2:])}
    tables = []
    for name, columns in schema.tables.items():
        total = db.read(f"SELECT COUNT(*) FROM {quoted(name)}")[0][0]
        sample = db.read(f"SELECT * FROM {quoted(name)} LIMIT {SAMPLE}")
        found = []
        for i, (column, kind) in enumerate(columns):
            values = [r[i] for r in sample if r[i] is not None and r[i] != ""]
            different = list(dict.fromkeys(values))
            numeric = bool(values) and all(isinstance(v, (int, float)) for v in values)
            if (name.lower(), column.lower()) in keys or KEY_NAME.search(column):
                role = "key"
            elif not values:
                role = "text"
            elif all(isinstance(v, str) and TIME.fullmatch(v) and len(v) >= 7 for v in values):
                role = "date"
            elif numeric and set(different) <= {0, 1} and len(different) == 2:
                role = "yes_no"
            elif numeric:
                role = "key" if NOT_A_MEASURE.search(column) else "number"
            elif sum(len(str(v)) for v in values) / len(values) > 42 or PRIVATE.search(column):
                role = "text"
            elif len(different) > 0.8 * len(values) and len(values) > 5:
                role = "text"  # nearly every row has its own value, so it names a row and can't split them
            elif len(different) <= 30:
                role = "group" if len(different) > 1 else "text"
            else:
                role = "name"
            examples = [] if PRIVATE.search(column) else [(str(v) if role == "key" else shown(v))[:32] for v in different[:3]]
            found.append(Column(column, kind, role, examples, len(different)))
        tables.append(Table(name, total, found))
    return tables


def main_tables(tables):
    """Tables with something to measure or group come first, then the bigger ones."""
    useful = [t for t in tables if t.rows]
    return sorted(useful, key=lambda t: (-min(4, len(t.of("number", "group", "date", "name"))), -t.rows))


def measures(table):
    """Numbers worth averaging: money first, and only one of a pair such as salary_min and salary_max."""
    ranked = sorted(table.of("number"), key=lambda c: (not MONEY.search(c.name), not VALUABLE.search(c.name)))
    kept = {}
    for column in ranked:
        family = frozenset(plain(column.name).split()) - {"minimum", "maximum", "lowest", "highest"}
        kept.setdefault(family, column)
    return list(kept.values())


def groups(table):
    """Columns to split by. The ones with a handful of values make the clearest charts."""
    return sorted(table.of("group", "name"), key=lambda c: (c.role != "group", not 3 <= c.different <= 16, table.columns.index(c)))


def many(word):
    word = plain(word)
    if re.search(r"(s|data|staff|people)$", word) and not re.search(r"(ss|us)$", word):
        return word
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if re.search(r"(s|x|ch|sh)$", word) else "s")


def one(word):
    forms = sorted(singulars(plain(word)), key=len)
    return next((f for f in forms if many(f) == plain(word)), plain(word))


# ---- suggested questions ----
def suggestions(tables):
    """Questions that this database can answer."""
    found = []
    for table in main_tables(tables)[:3]:
        things = many(table.name)
        split, measure, dates = groups(table), measures(table), table.of("date")
        some = [f"How many {things} are there?"]
        names = [c for c in split if c.role == "name"]
        if names or split:
            some.append(f"Which 5 {many((names or split)[0].name)} have the most {things}?")
        if measure and split:
            some.append(f"What is the average {plain(measure[0].name)} for each {plain(split[0].name)}?")
        if dates:
            some.append(f"How many {things} were there each month" + (f", by {plain(dates[0].name)}?" if len(dates) > 1 else "?"))
        if len(split) > 1:
            some.append(f"What percentage of {things} are in each {plain(split[1].name)}?")
        if measure:
            some.append(f"What are the lowest and highest {plain(measure[-1].name)}?")
        found.append(some)
    mixed = [q for group in zip(*[f + [None] * 6 for f in found]) for q in group if q] if found else []
    return mixed[:6]


def example(db, tables):
    """A question, its SQL and its real result for the home page, with the parts that belong together."""
    for table in main_tables(tables):
        column = next((c for c in table.of("name", "group") if c.different > 2), None)
        if column:
            size = min(5, column.different)
            t, c, things = quoted(table.name), column.name, many(table.name)
            shown_name = quoted(c) if not re.fullmatch(r"\w+", c) else c
            shown_table = t if not re.fullmatch(r"\w+", table.name) else table.name
            sql = f"SELECT {shown_name}, COUNT(*) FROM {shown_table} WHERE {shown_name} IS NOT NULL GROUP BY {shown_name} ORDER BY COUNT(*) DESC LIMIT {size}"
            return {
                "question": [["Which ", ""], [str(size), "limit"], [" ", ""], [many(c), "column"], [" have the ", ""], [f"most {things}", "count"], ["?", ""]],
                "sql": [
                    [["SELECT ", ""], [shown_name, "column"], [", ", ""], ["COUNT(*)", "count"]],
                    [[f"FROM {shown_table}", ""]],
                    [[f"WHERE {shown_name} IS NOT NULL", ""]],
                    [["GROUP BY ", ""], [shown_name, "column"]],
                    [["ORDER BY ", ""], ["COUNT(*) DESC", "count"]],
                    [["LIMIT ", ""], [str(size), "limit"]],
                ],
                "heads": [heading(c), f"Number of {things}"],
                "rows": [[shown(a), shown(b)] for a, b in db.read(sql)],
            }
    return None


# ---- dashboard ----
def plan(tables):
    """Choose the tiles. Each is small enough to load on its own."""
    main = main_tables(tables)
    if not main:
        return []
    tiles, first = [], main[0]
    t = quoted(first.name)
    add = lambda **tile: tiles.append({"id": len(tiles), **tile})
    for table in main[:3]:
        add(kind="count", table=table.name, title=f"Total {many(table.name)}", sql=f"SELECT COUNT(*) FROM {quoted(table.name)}")
    names = [c for c in first.of("name") if not PRIVATE.search(c.name)]
    for column in names[:2] if len(main) < 3 else names[:1]:
        add(kind="count", table=first.name, title=f"Different {many(column.name)}", sql=f"SELECT COUNT(DISTINCT {quoted(column.name)}) FROM {t}")
    scored = [(table, c) for table in main[:3] for c in measures(table)[:2] if VALUABLE.search(c.name)]
    for table, column in scored[: max(0, 4 - len(tiles))]:
        add(kind="average", table=table.name, title=f"Average {plain(column.name)}", sql=f"SELECT AVG({quoted(column.name)}) FROM {quoted(table.name)}")
    del tiles[4:]

    dated = next((table for table in main if table.of("date") and table.rows > 5), None)
    if dated:
        c = quoted(dated.of("date")[0].name)
        add(kind="trend", table=dated.name, column=dated.of("date")[0].name, title=f"{many(dated.name).capitalize()} over time",
            sql=f"SELECT substr({c}, 1, 7) AS month, COUNT(*) FROM {quoted(dated.name)} WHERE {c} != '' GROUP BY 1 ORDER BY 1")
    charts = 0
    for table in main[:3]:
        for column in groups(table)[: 3 if len(main) == 1 else 2 if table is first else 1]:
            c = quoted(column.name)
            add(kind="split", table=table.name, column=column.name, title=f"{many(table.name).capitalize()} by {plain(column.name)}", different=column.different,
                sql=f"SELECT {c}, COUNT(*) FROM {quoted(table.name)} WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 10")
            charts += 1
    for table in main[:2]:
        for column in measures(table)[: 2 if len(main) == 1 else 1]:
            add(kind="spread", table=table.name, column=column.name, title=f"How {plain(column.name)} is spread", different=column.different, sql="")
    pair = next(((table, m, g) for table in main[:2] for m in measures(table)[:1] for g in (table.of("name") or table.of("group"))[:1]), None)
    if pair and charts > 1:
        table, m, g = pair
        add(kind="compare", table=table.name, column=g.name, title=f"Average {plain(m.name)} by {plain(g.name)}",
            sql=f"SELECT {quoted(g.name)}, AVG({quoted(m.name)}) FROM {quoted(table.name)} WHERE {quoted(g.name)} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 10")
    return tiles


def fill(db, tile):
    """Run a tile's query. Return the tile with its value or chart, a short explanation and the SQL used."""
    tile = dict(tile)
    noun = many(tile["table"])
    if tile["kind"] in ("count", "average"):
        value = db.read(tile["sql"])[0][0]
        tile["value"] = None if value is None else round(value, 2)
        return tile
    if tile["kind"] == "spread":
        t, c = quoted(tile["table"]), quoted(tile["column"])
        low, high, middle = db.read(f"SELECT MIN({c}), MAX({c}), AVG({c}) FROM {t}")[0]
        if low is None or low == high:
            tile["empty"] = "Every value is the same, so there is nothing to compare."
            return tile
        whole = isinstance(low, int) and isinstance(high, int)
        few = tile["different"] <= 24
        if few:
            tile["sql"] = f"SELECT {c}, COUNT(*) FROM {t} WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 1"
        else:
            step = max(1, -(-(high - low) // 15)) if whole else (high - low) / 15
            tile["sql"] = f"SELECT CAST(({c} - {low}) / {step} AS INTEGER) * {step} + {low} AS {quoted(tile['column'])}, COUNT(*) FROM {t} WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY 1"
        rows = db.read(tile["sql"])
        tile["chart"] = {"type": "histogram", "values": [r[0] for r in rows], "weights": [r[1] for r in rows], "x": plain(tile["column"]).capitalize(), "y": f"Number of {noun}", "title": tile["title"]}
        if not few:
            tile["chart"]["edges"] = [low + i * step for i in range(int((rows[-1][0] - low) / step + 0.5) + 2)]
        tile["note"] = f"From {number(low)} to {number(high)}, with an average of {number(round(middle, 1))}."
        return tile

    rows = [r for r in db.read(tile["sql"]) if r[1] is not None]
    if len(rows) < 2:
        tile["empty"] = "There isn't enough data for a chart yet."
        return tile
    labels, values = [str(r[0]) for r in rows], [r[1] for r in rows]
    if tile["kind"] == "trend":
        c, t = quoted(tile["column"]), quoted(tile["table"])
        first, last = db.read(f"SELECT MIN({c}), MAX({c}) FROM {t} WHERE {c} != ''")[0]
        cut = []
        if len(rows) > 4:  # a month that is only partly covered would look like a sudden drop
            if len(first) >= 10 and int(first[8:10]) > 3:
                cut, labels, values = [labels[0]], labels[1:], values[1:]
            if len(last) >= 10 and int(last[8:10]) < 26:
                cut, labels, values = [*cut, labels[-1]], labels[:-1], values[:-1]
        if len(labels) > 72:
            years = {}
            for label, value in zip(labels, values):
                years[label[:4]] = years.get(label[:4], 0) + value
            labels, values = list(years), list(years.values())
        top = values.index(max(values))
        tile["note"] = f"The busiest was {period(labels[top])} with {number(values[top])}."
        if cut:
            tile["note"] += f" {' and '.join(period(x) for x in cut)} {'is' if len(cut) == 1 else 'are'} left out because {'it is' if len(cut) == 1 else 'they are'} not a full month."
        unit = "Year" if len(labels[0]) == 4 else "Month"
        tile["chart"] = {"type": "line", "labels": labels, "series": [{"name": tile["title"], "values": values}], "x": unit, "y": f"Number of {noun}", "title": tile["title"], "time": True}
        return tile
    measure = heading(re.search(r"(AVG\(.*?\)|COUNT\(\*\))", tile["sql"])[1].replace('"', ""), noun)
    tile["chart"] = {"type": "bars", "labels": [shown(x) for x in labels], "series": [{"name": measure, "values": values}], "x": plain(tile["column"]).capitalize(), "y": measure, "title": tile["title"]}
    high, low = values[0], values[-1]
    more = len(rows) == 10 and tile.get("different", 11) > 10
    if low and high / low < 1.05:
        tile["note"] = f"Almost even: {'the top 10 are' if more else 'all are'} between {number(round(low, 1))} and {number(round(high, 1))}."
    else:
        tile["note"] = f"{shown(labels[0])} is highest with {number(round(high, 1))}" + (f", {high / low:.1f} times {shown(labels[-1])}." if low and not more else ".")
    return tile


TYPES = {"key": "Identifier", "date": "Date", "number": "Number", "yes_no": "Yes or no", "group": "Category", "name": "Name", "text": "Text"}


def describe(tables, links):
    """The structure in words that don't need database knowledge."""
    return {
        "tables": [
            {"name": t.name, "label": many(t.name).capitalize(), "rows": t.rows,
             "columns": [{"name": c.name, "label": plain(c.name).capitalize(), "type": TYPES[c.role], "stored": c.type or "ANY", "examples": c.examples, "private": bool(PRIVATE.search(c.name))} for c in t.columns]}
            for t in tables
        ],
        "links": [{"from": a, "column": b, "to": c, "key": d, "text": f"Each {one(a)} can point to one {one(c)}, through {plain(b)}."} for a, b, c, d in links],
    }
