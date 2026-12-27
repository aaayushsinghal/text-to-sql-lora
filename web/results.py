"""Turns query results into readable text, and decides which chart suits them."""

import re
from datetime import datetime

from database import DatabaseError
from relationships import KEY_NAME, words_of

TIME = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-[0-3]\d)?)?(?:[ T]\d\d:\d\d.*)?")
WORDS = {"COUNT": "Number", "AVG": "Average", "SUM": "Total", "MAX": "Highest", "MIN": "Lowest"}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


# ---- text ----
def number(value):
    """1615940 -> 1,615,940 and 82469.8617 -> 82,469.86"""
    if isinstance(value, int):
        return f"{value:,}"
    if value == int(value) and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.2f}" if abs(value) >= 1 else f"{value:.3g}"


def shown(value):
    if value is None:
        return "–"
    if isinstance(value, (int, float)):
        return number(value)
    return " ".join(str(value).split())


def plain(name):
    """company_size -> company size, salary_min -> minimum salary"""
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").lower().split()
    for end, full in (("min", "minimum"), ("max", "maximum")):  # salary_min -> minimum salary
        if end in words and len(words) > 1:
            words.remove(end)
            words.insert(0, full)
    return " ".join(words)


def period(text):
    """2022-07 -> Jul 2022"""
    text = str(text)
    if re.fullmatch(r"\d{4}-\d\d", text):
        return f"{MONTHS[int(text[5:]) - 1]} {text[:4]}"
    if re.match(r"\d{4}-\d\d-\d\d", text):
        return f"{int(text[8:10])} {MONTHS[int(text[5:7]) - 1]} {text[:4]}"
    return text


def heading(name, noun="rows"):
    """A readable column heading: AVG(company_size) -> Average company size."""
    text = name.strip()
    found = re.fullmatch(r"(?:ROUND\()?\s*(COUNT|AVG|SUM|MAX|MIN)\s*\((.*?)\)\s*(?:,\s*\d+\s*\))?\)?", text, re.I | re.S)
    if found:
        kind, inside = WORDS[found[1].upper()], found[2]
        if inside.strip() == "*":
            return f"Number of {noun}"
        inside = re.sub(r"\bdistinct\b", "", inside, flags=re.I)
        columns = list(dict.fromkeys(c for c in re.findall(r"[A-Za-z_]\w*", re.sub(r"\w+\.", "", inside))))
        if len(columns) == 1:
            return f"{kind} of {plain(columns[0])}" if kind == "Number" else f"{kind} {plain(columns[0])}"
        shared = {c.split("_")[0] for c in columns}
        return f"{kind} {plain(shared.pop())}" if len(shared) == 1 else kind
    if "100.0" in text or "100 *" in text:
        return "Percent"
    if re.search(r"substr\(.*,\s*1,\s*7\)|%Y-%m", text, re.I):
        return "Month"
    if re.search(r"substr\(.*,\s*1,\s*4\)|%Y", text, re.I):
        return "Year"
    if re.fullmatch(r'"?[\w ]+"?', text):
        return plain(text.strip('"')).capitalize()
    return "Result"


# ---- a better table ----
def with_ranking_value(sql):
    """'SELECT company ... ORDER BY COUNT(*)' hides the count. Return the SQL that also shows it, or ''."""
    flat = " ".join(sql.split()).rstrip("; ")
    found = re.fullmatch(r"SELECT ([\w.\", ]+?) FROM (.+ GROUP BY .+) ORDER BY ((?:COUNT|SUM|AVG|MIN|MAX)\s*\(.+\))( DESC| ASC)?( LIMIT \d+(?: OFFSET \d+)?)?", flat, re.I)
    if not found or re.search(r"\b(UNION|INTERSECT|EXCEPT)\b", flat, re.I) or re.match(r"DISTINCT\b", found[1], re.I):
        return ""
    value, depth = found[3], 0
    for i, letter in enumerate(value):  # it must be exactly one function call
        depth += (letter == "(") - (letter == ")")
        if depth < 0 or (depth == 0 and letter == ")" and i < len(value) - 1):
            return ""
    if depth or found[2].count("(") != found[2].count(")"):
        return ""
    return f"SELECT {found[1]}, {value} FROM {found[2]} ORDER BY {value}{found[4] or ''}{found[5] or ''}"


def improve(db, sql, result):
    """Add the value a ranking is sorted by, if that gives the same rows."""
    better = with_ranking_value(sql)
    if better:
        try:
            names, rows, more = db.query(better)
        except DatabaseError:
            return sql, result
        if [r[:-1] for r in rows] == [tuple(r) for r in result[1]]:
            return better, (names, rows, more)
    return sql, result


def count_all(db, sql):
    """How many rows the full result has, or None if that takes too long."""
    try:
        return db.read(f"SELECT COUNT(*) FROM ({sql.strip().rstrip(';')})")[0][0]
    except DatabaseError:
        return None


def used_names(sql, tables):
    """Which tables and columns the SQL uses, for highlighting: ['jobs', 'jobs.country']"""
    words = {word for kind, word in words_of(sql) if kind == "name"}
    used = []
    for table, columns in tables.items():
        if table.lower() in words:
            used.append(table)
            used += [f"{table}.{c}" for c, _ in columns if c.lower() in words]
    return used


# ---- what kind of columns are these? ----
def kinds(names, rows):
    """Return 'number', 'time', 'text' or 'empty' for each column."""
    found = []
    for i, name in enumerate(names):
        values = [r[i] for r in rows if r[i] is not None]
        if not values:
            found.append("empty")
        elif all(isinstance(v, (int, float)) for v in values):
            year = all(isinstance(v, int) and 1900 <= v <= 2100 for v in values) and re.search(r"year", name, re.I)
            found.append("time" if year else "text" if KEY_NAME.search(name) else "number")
        elif all(isinstance(v, str) and TIME.fullmatch(v) for v in values):
            found.append("time")
        else:
            found.append("text")
    return found


def choose_chart(names, rows, noun="rows", most=15):
    """Return what to draw as plain data, or None if a table says it better."""
    if not 2 <= len(rows) or len(names) > 4:
        return None
    rows = [r for r in rows if all(v is not None for v in r)]
    if len(rows) < 2:
        return None
    kind = kinds(names, rows)
    heads = [heading(n, noun) for n in names]
    numbers = [i for i, k in enumerate(kind) if k == "number"]
    times = [i for i, k in enumerate(kind) if k == "time"]
    texts = [i for i, k in enumerate(kind) if k == "text"]
    column = lambda i, some=rows: [r[i] for r in some]

    if len(names) == 1 and numbers and len(rows) >= 20:
        return {"type": "histogram", "values": column(0), "weights": None, "x": heads[0], "y": "Count", "title": f"How {heads[0].lower()} is spread"}
    if not numbers:
        return None
    if len(names) == 2 and len(numbers) == 2 and len(set(column(0))) == len(rows) and names[1].lower().startswith("count") and len(rows) >= 3:
        rows = sorted(rows)
        return {"type": "histogram", "values": column(0, rows), "weights": column(1, rows), "x": heads[0], "y": heads[1], "title": f"{heads[1]} by {heads[0].lower()}"}
    if len(times) == 1 and not texts:
        rows = sorted(rows, key=lambda r: str(r[times[0]]))
        if len(set(column(times[0], rows))) < len(rows):
            return None
        labels = [str(v) for v in column(times[0], rows)]
        some = similar(numbers, rows)[:3]
        series = [{"name": heads[i], "values": column(i, rows)} for i in some]
        return {"type": "line" if len(rows) > 3 else "bars", "labels": labels, "series": series, "x": heads[times[0]], "y": heads[some[0]] if len(some) == 1 else "Value", "title": f"{heads[some[0]]} over time" if len(some) == 1 else "Change over time", "time": True}
    groups = texts + times
    if len(groups) == 1:
        some = similar(numbers, rows)[:3]
        labels = [shown(v) for v in column(groups[0])]
        if len(set(labels)) < len(labels):
            return None
        cut = rows[:most]
        series = [{"name": heads[i], "values": column(i, cut)} for i in some]
        title = f"{heads[some[0]]} by {heads[groups[0]].lower()}" if len(some) == 1 else f"Comparison by {heads[groups[0]].lower()}"
        return {"type": "bars", "labels": labels[:most], "series": series, "x": heads[groups[0]], "y": heads[some[0]] if len(some) == 1 else "Value", "title": title, "left_out": len(rows) - len(cut)}
    if len(groups) == 2 and len(numbers) == 1:
        a, b = sorted(groups, key=lambda i: len(set(column(i))))
        first, second = list(dict.fromkeys(column(a))), list(dict.fromkeys(column(b)))
        if not 2 <= len(first) <= 3 or len(second) > (60 if b in times else 10) or len(rows) != len({(r[a], r[b]) for r in rows}):
            return None
        if b in times:
            second.sort(key=str)
        values = {(r[a], r[b]): r[numbers[0]] for r in rows}
        series = [{"name": shown(f), "values": [values.get((f, s)) for s in second]} for f in first]
        return {"type": "line" if b in times and len(second) > 3 else "bars", "labels": [str(s) if b in times else shown(s) for s in second], "series": series, "x": heads[b], "y": heads[numbers[0]], "title": f"{heads[numbers[0]]} by {heads[b].lower()} and {heads[a].lower()}", "time": b in times}
    return None


def similar(numbers, rows):
    """Only numbers of a similar size can share one axis. Always keeps the first."""
    size = lambda i: max(abs(r[i]) for r in rows) or 1
    return [i for i in numbers if 1 / 8 <= size(i) / size(numbers[0]) <= 8]


# ---- the answer in words ----
def small_table(names, rows, noun):
    return "\n".join([" | ".join(heading(n, noun) for n in names)] + [" | ".join(shown(v)[:60] for v in r) for r in rows])


def numbers_in(text):
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def sentence(names, rows, total, noun):
    """A safe summary made by code, used for long results and when the model's sentence can't be trusted."""
    if not rows:
        return "Nothing in the data matches this question."
    if len(rows) == 1 and len(names) == 1:
        return f"The answer is {shown(rows[0][0])}."
    kind = kinds(names, rows)
    values = [i for i, k in enumerate(kind) if k == "number"]
    labels = [i for i, k in enumerate(kind) if k in ("text", "time")]
    if len(names) <= 3 and len(values) == 1 and labels and len(rows) > 1 and (total or 0) == len(rows):
        some = [r for r in rows if r[values[0]] is not None]
        high, low = max(some, key=lambda r: r[values[0]]), min(some, key=lambda r: r[values[0]])
        name = lambda r: " · ".join(period(r[i]) if kind[i] == "time" else shown(r[i]) for i in labels)
        return f"{name(high)} is highest with {shown(high[values[0]])}. {name(low)} is lowest with {shown(low[values[0]])}."
    if len(names) == 1:
        first = ", ".join(shown(r[0]) for r in rows[:3])
        return f"{number(total)} found, starting with {first}." if total and total > 3 else f"{first}."
    return f"{number(total)} {'matches' if total != 1 else 'match'} found." if total else f"More than {number(len(rows))} matches found."


def in_words(write, question, names, rows, total, noun):
    """Let the model word a small result, but only accept numbers that are really in it."""
    if not rows or len(rows) > 8 or len(names) > 3 or total != len(rows) or sum(len(shown(v)) for r in rows for v in r) > 500:
        return sentence(names, rows, total, noun)
    table = small_table(names, rows, noun)
    text = " ".join(write(question, table).split())
    bad = not text or len(text) > 420 or not re.search(r"[.!?]$", text) or numbers_in(text) - numbers_in(table) - numbers_in(question)
    return sentence(names, rows, total, noun) if bad else text


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")
