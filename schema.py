"""Reads the tables and columns from the database, so the model always sees the real structure.

schema.text() is checked against the database before every question and is rebuilt when a table or
column was added, renamed or removed. Facts that a database can't tell us, such as what "salary"
means, are in schema_notes.json. A note is left out when one of its columns no longer exists.
"""

import json
import re
from pathlib import Path

from database import DatabaseError, SettingsError
from relationships import find_links, quoted

NOTES_FILE = Path(__file__).resolve().parent / "schema_notes.json"
FEW_VALUES = 10  # list the values of a text column when it has at most this many
STRUCTURE = "SELECT name, sql FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY rowid"


def shown(name):
    """Write a name as the model should use it. Only unusual names need quotes."""
    return name if re.fullmatch(r"[A-Za-z_]\w*", name) else quoted(name)


def load_notes(path):
    try:
        notes = json.loads(path.read_text(encoding="utf-8"))
        return [({column.lower() for column in n["columns"]}, str(n["note"])) for n in notes]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as problem:
        raise SettingsError(f"{path.name} isn't written correctly.") from problem


class Schema:
    def __init__(self, db, notes_file=NOTES_FILE):
        self.db = db
        self.notes_file = notes_file
        self.tables = {}  # table name -> [(column name, type), ...]
        self.links = []  # (table, column, other table, other column)
        self.labels = {}  # table name -> the columns that name a row, such as name or title
        self._structure = None
        self._text = ""

    def text(self):
        """Describe the current structure for the model."""
        self.refresh()
        return self._text

    def refresh(self, force=False):
        """Read the structure again if it changed. Return True if it was read."""
        structure = self.db.read(STRUCTURE)
        if structure == self._structure and not force:
            return False
        tables, keys, declared = {}, {}, []
        for table, _ in structure:
            info = self.db.read(f"PRAGMA table_info({quoted(table)})")
            tables[table] = [(row[1], (row[2] or "").split("(")[0].strip().upper()) for row in info]
            keys[table] = [row[1] for row in info if row[5]]
        for table in tables:
            for row in self.db.read(f"PRAGMA foreign_key_list({quoted(table)})"):
                other, column, target = row[2], row[3], row[4]
                target = target or next(iter(keys.get(other, [])), column)
                declared.append((table, column, other, target))
        links = find_links(self.db, tables, keys, declared)
        lines = [f"{shown(t)}({', '.join(f'{shown(c)} {kind}'.strip() for c, kind in columns)})" for t, columns in tables.items()]
        if links:
            lines.append("Links: " + ", ".join(f"{shown(t)}.{shown(c)} = {shown(o)}.{shown(k)}" for t, c, o, k in links))
        notes = self._notes(tables)
        if notes:
            lines += ["Notes:", *(f"- {note}" for note in notes)]
        labels = {t: self._label(t, tables[t]) for t in {o for _, _, o, _ in links}}
        # Everything was read without an error, so replace the old structure in one go.
        self.tables, self.links, self.labels = tables, links, labels
        self._text, self._structure = "\n".join(lines), structure
        return True

    def _label(self, table, columns):
        """Find the columns people use to name a row. Return an empty list if that isn't clear."""
        names = [c for c, _ in columns]
        first_last = [c for c in names if re.fullmatch(r"(first|last|f|l)_?name", c, re.I)]
        if len(first_last) == 2:
            return first_last
        clear = [c for c in names if re.fullmatch(r"(\w*_)?(name|title)", c, re.I)]
        if clear:
            return clear[:1]
        unique = []
        for column, kind in columns:
            last = column.lower().rsplit("_", 1)[-1]
            if sum(c.lower().rsplit("_", 1)[-1] == last for c in names) > 1:
                continue  # start_city and end_city describe a route, but don't name it
            if "TEXT" in kind or "CHAR" in kind:
                c = quoted(column)
                try:
                    rows, different = self.db.read(f"SELECT COUNT(*), COUNT(DISTINCT {c}) FROM {quoted(table)}")[0]
                except DatabaseError:
                    return []
                if rows and rows == different:
                    unique.append(column)
        return unique if len(unique) == 1 else []

    def _notes(self, tables):
        """Return the written notes that still apply, plus the values of columns with only a few."""
        existing = {f"{t}.{c}".lower() for t, columns in tables.items() for c, _ in columns}
        kept = [(columns, note) for columns, note in load_notes(self.notes_file) if columns <= existing]
        covered = set().union(*(columns for columns, _ in kept))
        result = [note for _, note in kept]
        for table, columns in tables.items():
            for column, kind in columns:
                if ("CHAR" in kind or "TEXT" in kind) and f"{table}.{column}".lower() not in covered:
                    values = self._few_values(table, column)
                    if values:
                        name = shown(column) if len(tables) == 1 else f"{shown(table)}.{shown(column)}"
                        result.append(f"{name}: {', '.join(values)}")
        return result

    def _few_values(self, table, column):
        """Return all values of a column if there are only a few short ones."""
        t, c, most = quoted(table), quoted(column), FEW_VALUES + 1
        try:
            # Most columns have many values, and the first rows show that quickly.
            if len(self.db.read(f"SELECT DISTINCT {c} FROM (SELECT {c} FROM {t} LIMIT 2000) LIMIT {most}")) == most:
                return []
            rows = self.db.read(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL LIMIT {most}")
        except DatabaseError:
            return []  # the values are only a help, so carry on without them
        values = sorted(str(row[0]) for row in rows)
        if len(values) == most or len(values) < 2 or any(not v.strip() or len(v) > 30 or "\n" in v for v in values):
            return []
        return values
