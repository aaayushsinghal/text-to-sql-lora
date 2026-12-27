import sqlite3
from unittest.mock import Mock

import pytest

from scripts.compare_reports import compare
from text2sql.executor import SQLRejected, check_sql, execute_sql
from text2sql.repair import improve_prediction, repair_sql
from text2sql.schema import extract_schema


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript("""
        CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, nickname TEXT);
        CREATE TABLE entries(id INTEGER PRIMARY KEY, person_id INTEGER REFERENCES people(id), status TEXT);
        CREATE TABLE links(a INTEGER REFERENCES people(id), b INTEGER REFERENCES people(id), nickname TEXT);
        INSERT INTO people VALUES (2, 'Sam', 'S');
        INSERT INTO entries VALUES (10, 2, 'Night'), (11, 2, 'Day'), (12, 2, 'DAY');
    """)
    connection.close()
    return path, extract_schema(path)


def test_join_preserves_identifier(db):
    path, schema = db
    sql, edits = repair_sql(path, schema, "SELECT id, name FROM entries WHERE id = 10")
    assert edits == ["foreign-key join"]
    assert execute_sql(path, sql).rows == [(10, "Sam")]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT name FROM links",
        "SELECT nickname FROM entries",
        "SELECT name FROM entries WHERE EXISTS (SELECT 1 FROM people)",
        "SELECT name FROM entries WHERE person_id IN (SELECT id FROM people)",
    ],
)
def test_uncertain_joins_abstain(db, sql):
    assert repair_sql(*db, sql) == (sql, [])


def test_alias_and_spelling(db):
    path, schema = db
    sql, edits = repair_sql(
        path, schema, "SELECT e.name FROM entries e JOIN people p ON e.person_id=p.id"
    )
    assert edits == ["column alias"]
    assert execute_sql(path, sql).rows == [("Sam",)] * 3
    sql, edits = repair_sql(path, schema, "SELECT name FROM peoples")
    assert edits == ["table spelling"]
    assert execute_sql(path, sql).rows == [("Sam",)]


@pytest.mark.parametrize("value", ["'night'", '"night"'])
def test_unique_value(db, value):
    path, schema = db
    query = f"SELECT id FROM entries WHERE status={value}"
    assert repair_sql(path, schema, query, match_case=False) == (query, [])
    sql, edits = repair_sql(path, schema, query)
    assert edits == ["value capitalization"]
    assert execute_sql(path, sql).rows == [(10,)]
    query = "SELECT id FROM entries WHERE status='day'"
    assert repair_sql(path, schema, query) == (query, [])


def test_retry_once(db):
    model = Mock()
    model.predict.return_value = "SELECT name FROM people"
    original = "SELECT fullname FROM people"
    assert improve_prediction(model, *db, "List names", original) == (
        model.predict.return_value,
        ["model retry"],
    )
    model.predict.assert_called_once()
    model.reset_mock()
    model.predict.return_value = "DROP TABLE people"
    assert improve_prediction(model, *db, "List names", original) == (original, [])
    model.predict.assert_called_once()
    assert execute_sql(db[0], "SELECT count(*) FROM people").rows == [(1,)]


def test_no_retry_for_valid_or_unsafe(db):
    model = Mock()
    for sql in (
        "SELECT id FROM people",
        "DROP TABLE people",
        "SELECT 1; DELETE FROM people",
    ):
        assert improve_prediction(model, *db, "List people", sql) == (sql, [])
    model.predict.assert_not_called()
    with pytest.raises(SQLRejected):
        check_sql(db[0], "DELETE FROM people")


def test_compare_rejects_mixed_settings():
    with pytest.raises(ValueError, match="repair"):
        compare({}, {"repair": True})
    with pytest.raises(ValueError, match="repair"):
        compare({"variant": "identifiers"}, {"repair": True})


def test_ui_repair_is_optional(db, tmp_path, monkeypatch):
    from text2sql import ui

    monkeypatch.setattr(ui, "PROCESSED", tmp_path / "missing")
    model = Mock()
    original = "SELECT id, name FROM entries"
    model.predict.return_value = original
    monkeypatch.setattr(
        "text2sql.inference.load_predictor", lambda *args, **kwargs: model
    )
    app = ui.build_demo(mac=True)
    generate = next(f.fn for f in app.fns.values() if f.name == "generate")
    run = next(f.fn for f in app.fns.values() if f.name == "run")
    args = (None, str(db[0]), "List entry names", False)
    assert generate(*args, False)[0] == original
    sql, message = generate(*args, True)
    assert "JOIN" in sql and "foreign-key join" in message
    assert run(*args[:2], original)[1].startswith("Query rejected")
    assert "rows returned" in run(*args[:2], sql)[1]
