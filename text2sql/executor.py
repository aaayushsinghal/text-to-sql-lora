"""Defense in depth for local SQLite: AST validation, read-only URI, authorizer, limits."""

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import sqlglot
from sqlglot import exp


class SQLRejected(ValueError):
    pass


@dataclass
class Result:
    columns: list
    rows: list


DANGEROUS_FUNCTIONS = {
    "load_extension",
    "readfile",
    "writefile",
    "edit",
    "fts3_tokenizer",
}


def validate_sql(sql):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 100_000:
        raise SQLRejected("SQL must be non-empty and at most 100,000 characters")
    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except sqlglot.errors.SqlglotError as e:
        raise SQLRejected(f"Invalid SQL: {e}") from e
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise SQLRejected("Only one SELECT/WITH query is allowed")
    tree = statements[0]
    for node in tree.walk():
        if isinstance(
            node,
            (
                exp.Insert,
                exp.Update,
                exp.Delete,
                exp.Create,
                exp.Drop,
                exp.Command,
                exp.Into,
            ),
        ):
            raise SQLRejected("Only read-only queries are allowed")
        if (
            isinstance(node, exp.Func)
            and node.sql_name().lower() in DANGEROUS_FUNCTIONS
        ):
            raise SQLRejected("Unsafe function")
        if isinstance(node, exp.Anonymous) and node.name.lower() in DANGEROUS_FUNCTIONS:
            raise SQLRejected("Unsafe function")
    return tree


def execute_sql(path, sql, timeout=2.0, max_rows=10000, *, parameters=()):
    return _run(path, sql, timeout, max_rows, parameters, False)


def check_sql(path, sql):
    """Resolve identifiers and plan the read-only query without running it."""
    _run(path, sql, 0.5, 1000, (), True)


def _run(path, sql, timeout, max_rows, parameters, explain):
    validate_sql(sql)
    if timeout <= 0 or max_rows < 1:
        raise ValueError("Positive limits required")
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=timeout)
    deadline = time.monotonic() + timeout
    try:
        con.execute("PRAGMA query_only=ON")
        con.enable_load_extension(False)
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 100_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        allowed = {
            sqlite3.SQLITE_SELECT,
            sqlite3.SQLITE_READ,
            sqlite3.SQLITE_FUNCTION,
            sqlite3.SQLITE_RECURSIVE,
        }

        def authorize(action, arg1, arg2, db, trigger):
            if action not in allowed or (
                action == sqlite3.SQLITE_FUNCTION
                and (arg2 or "").lower() in DANGEROUS_FUNCTIONS
            ):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        con.set_authorizer(authorize)
        con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        cursor = con.execute(
            ("EXPLAIN QUERY PLAN " if explain else "") + sql, parameters
        )
        rows = cursor.fetchmany(max_rows + 1)
        if len(rows) > max_rows:
            raise SQLRejected(f"Result exceeds {max_rows} rows; narrow your query")
        return Result([c[0] for c in cursor.description], rows)
    except sqlite3.Error as e:
        raise SQLRejected(f"SQLite rejected query: {e}") from e
    finally:
        con.close()
