"""Turns a question into SQL and a result. If the SQL looks wrong, the model is told why and tries again."""

import re
from dataclasses import dataclass

from database import DatabaseError, QueryFailed
from checks import repeated_rows, repeats_in_count, shows_id
from relationships import NOT_ALIASES, advice, path, words_of, wrong_joins

RETRIES = 2  # the last one is only used when the first one helped


@dataclass
class Answer:
    sql: str
    result: tuple  # what Database.query returns
    first_sql: str = ""  # the SQL that was replaced, if it was corrected
    warning: str = ""


def missing_column_help(error, sql, schema):
    """For 'no such column', say which tables have it and how to reach them."""
    found = re.search(r"no such column: (?:\w+\.)*(\w+)", error)
    if not found:
        return ""
    column = found[1].lower()
    owners = [t for t, columns in schema.tables.items() if column in (c.lower() for c, _ in columns)]
    if not owners:
        return f" No table has a column called {found[1]}."
    text = f" {found[1]} is in {', '.join(owners)}."
    names = {word for kind, word in words_of(sql) if kind == "name"}
    used = [t for t in schema.tables if t.lower() in names]
    if len(owners) == 1 and owners[0] in used:
        # The table is there, so the wrong short name was used for it.
        alias = re.search(rf'\b(?:from|join)\s+"?{re.escape(owners[0])}"?\s+(?:as\s+)?(\w+)', sql, re.I)
        name = alias[1] if alias and alias[1].lower() not in NOT_ALIASES else owners[0]
        return f" Write it as {name}.{found[1]}."
    if len(owners) == 1 and used:
        links = min((path(schema.links, t, owners[0]) for t in used), key=lambda chain: len(chain) or 99)
        if links:
            text += " Use these links: " + ", ".join(f"{t}.{c} = {o}.{k}" for t, c, o, k in links) + "."
    return text


@dataclass
class Try:
    sql: str
    problem: int  # 0 is good, higher is worse
    message: str = ""  # what to tell the model
    result: tuple = None
    error: DatabaseError = None


DOUBTFUL_OUTPUT, WRONG_JOIN, FAILED, REFUSED = 1, 2, 3, 4
WARNINGS = {
    DOUBTFUL_OUTPUT: "Check this answer: it may repeat rows or show an ID instead of a name.",
    WRONG_JOIN: "Check this answer: the tables may be joined the wrong way.",
}


def try_out(sql, db, schema, question, checks):
    """Run the SQL and look for problems."""
    join = advice(wrong_joins(sql, schema.tables, schema.links), schema.links)
    try:
        result = db.query(sql)
    except DatabaseError as error:
        error.sql = sql
        if not isinstance(error, QueryFailed):  # blocked, too slow or unavailable
            return Try(sql, REFUSED, error=error)
        return Try(sql, FAILED, f"{error}{missing_column_help(str(error), sql, schema)} {join}".strip(), error=error)
    if join:
        return Try(sql, WRONG_JOIN, join, result)
    if checks:
        found = (shows_id(question, sql, schema), repeats_in_count(question, sql, schema) or repeated_rows(question, sql, result))
        if any(found):
            return Try(sql, DOUBTFUL_OUTPUT, " ".join(x for x in found if x), result)
    return Try(sql, 0, result=result)


def answer(write, db, schema, question, checks=True):
    """Answer a question. write(question, tables, previous) must return SQL from the model.

    checks=False leaves out the checks for repeated rows and IDs, to measure what they add.
    """
    tables = schema.text()
    first = best = try_out(write(question, tables, None), db, schema, question, checks)
    for _ in range(RETRIES):
        if best.problem in (0, REFUSED):
            break
        new = try_out(write(question, tables, (best.sql, best.message)), db, schema, question, checks)
        if new.problem >= best.problem:
            break  # no better, so keep what we have
        best = new
    if best.error:
        raise best.error
    return Answer(best.sql, best.result, "" if best is first else first.sql, WARNINGS.get(best.problem, ""))
