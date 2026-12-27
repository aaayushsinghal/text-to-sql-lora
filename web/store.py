"""Keeps questions, answers and connected databases on this computer (data/app/workspace.db)."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from web.results import now

TABLES = """
CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, name TEXT, path TEXT, uploaded INTEGER, added TEXT);
CREATE TABLE IF NOT EXISTS notebooks(id TEXT PRIMARY KEY, source TEXT, title TEXT, changed TEXT);
CREATE TABLE IF NOT EXISTS cards(id TEXT PRIMARY KEY, notebook TEXT REFERENCES notebooks(id) ON DELETE CASCADE, position INTEGER, content TEXT);
CREATE TABLE IF NOT EXISTS tiles(source TEXT, version TEXT, title TEXT, content TEXT, PRIMARY KEY(source, title));
CREATE INDEX IF NOT EXISTS cards_by_notebook ON cards(notebook, position);
"""


def new_id():
    return uuid.uuid4().hex[:12]


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as con:
            con.executescript(TABLES)
        self.path.chmod(0o600)

    @contextmanager
    def _open(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys = ON")
            with con:
                yield con
        finally:
            con.close()

    def _all(self, sql, *values):
        with self._open() as con:
            return [dict(r) for r in con.execute(sql, values)]

    def _one(self, sql, *values):
        return next(iter(self._all(sql, *values)), None)

    def _do(self, sql, *values):
        with self._open() as con:
            return con.execute(sql, values).rowcount

    # ---- databases ----
    def set_main_source(self, path):
        """The database from the settings is always in the list."""
        self._do(
            "INSERT INTO sources VALUES ('main', ?, ?, 0, ?) ON CONFLICT(id) DO UPDATE SET path = excluded.path, name = excluded.name",
            path.stem.replace("_", " ").title(), str(path), now(),
        )

    def sources(self):
        return self._all("SELECT * FROM sources ORDER BY id != 'main', added")

    def source(self, key):
        return self._one("SELECT * FROM sources WHERE id = ?", key)

    def add_source(self, key, name, path):
        self._do("INSERT INTO sources VALUES (?, ?, ?, 1, ?)", key, name, str(path), now())

    def remove_source(self, key):
        self._do("DELETE FROM notebooks WHERE source = ?", key)
        self._do("DELETE FROM tiles WHERE source = ?", key)
        self._do("DELETE FROM sources WHERE id = ? AND uploaded = 1", key)

    # ---- finished dashboard tiles, so a big table is only read once ----
    def tile(self, source, version, title):
        found = self._one("SELECT content FROM tiles WHERE source = ? AND version = ? AND title = ?", source, version, title)
        return json.loads(found["content"]) if found else None

    def save_tile(self, source, version, title, content):
        self._do("INSERT OR REPLACE INTO tiles VALUES (?, ?, ?, ?)", source, version, title, json.dumps(content))

    # ---- notebooks ----
    def notebooks(self, source):
        return self._all(
            "SELECT n.id, n.title, n.changed, COUNT(c.id) AS cards FROM notebooks n JOIN cards c ON c.notebook = n.id "
            "WHERE n.source = ? GROUP BY n.id ORDER BY n.changed DESC LIMIT 200", source)

    def notebook(self, key):
        found = self._one("SELECT * FROM notebooks WHERE id = ?", key)
        if found:
            found["cards"] = [json.loads(r["content"]) for r in self._all("SELECT content FROM cards WHERE notebook = ? ORDER BY position", key)]
        return found

    def rename(self, key, title):
        return self._do("UPDATE notebooks SET title = ? WHERE id = ?", title, key)

    def delete_notebook(self, key):
        return self._do("DELETE FROM notebooks WHERE id = ?", key)

    # ---- cards ----
    def add_card(self, notebook, source, card):
        with self._open() as con:
            con.execute("INSERT OR IGNORE INTO notebooks VALUES (?, ?, ?, ?)", (notebook, source, card["question"][:80], now()))
            con.execute("UPDATE notebooks SET changed = ? WHERE id = ?", (now(), notebook))
            con.execute(
                "INSERT INTO cards SELECT ?, ?, COALESCE(MAX(position), 0) + 1, ? FROM cards WHERE notebook = ?",
                (card["id"], notebook, json.dumps(card, ensure_ascii=False), notebook))

    def update_card(self, card):
        return self._do("UPDATE cards SET content = ? WHERE id = ?", json.dumps(card, ensure_ascii=False), card["id"])

    def card(self, key):
        found = self._one("SELECT c.content, c.notebook, n.source FROM cards c JOIN notebooks n ON n.id = c.notebook WHERE c.id = ?", key)
        return {**json.loads(found["content"]), "notebook": found["notebook"], "source": found["source"]} if found else None

    def delete_card(self, key):
        return self._do("DELETE FROM cards WHERE id = ?", key)
