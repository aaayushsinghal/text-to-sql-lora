"""Run: .venv-v1/bin/python -m unittest discover tests"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "training")]

from database import Database, DatabaseUnavailable, QueryBlocked, Settings, SettingsError
from prompt import JOBS_SCHEMA
from schema import Schema


class SchemaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path, self.notes = self.folder / "shop.db", self.folder / "notes.json"
        self.change(
            "CREATE TABLE buyers(id INTEGER PRIMARY KEY, name VARCHAR(40), level TEXT)",
            'CREATE TABLE "order list"(id INTEGER, buyer INTEGER REFERENCES buyers, "total cost" REAL)',
            "INSERT INTO buyers(name, level) SELECT 'Buyer ' || value, CASE value % 2 WHEN 0 THEN 'Gold' ELSE 'Basic' END FROM json_each('[1,2,3,4,5,6,7,8,9,10,11,12]')",
        )
        self.notes.write_text(json.dumps([{"columns": ["buyers.name"], "note": "name is the full name"}, {"columns": ["buyers.gone"], "note": "old note"}]))
        self.db = Database(Settings(self.path, 5, 5))
        self.addCleanup(self.db.close)
        self.schema = Schema(self.db, self.notes)

    def change(self, *statements, path=None):
        con = sqlite3.connect(path or self.path)
        for sql in statements:
            con.execute(sql)
        con.commit()
        con.close()

    def test_describes_tables_links_notes_and_values(self):
        self.assertEqual(
            self.schema.text(),
            "buyers(id INTEGER, name VARCHAR, level TEXT)\n"
            '"order list"(id INTEGER, buyer INTEGER, "total cost" REAL)\n'
            'Links: "order list".buyer = buyers.id\n'
            "Notes:\n- name is the full name\n- buyers.level: Basic, Gold",
        )

    def test_reads_again_only_when_the_structure_changes(self):
        self.assertTrue(self.schema.refresh())
        self.assertFalse(self.schema.refresh())
        self.change("INSERT INTO buyers(name) VALUES ('new row')")
        self.assertFalse(self.schema.refresh())
        self.assertTrue(self.schema.refresh(force=True))

    def test_added_renamed_and_removed(self):
        self.schema.text()
        self.change("ALTER TABLE buyers ADD COLUMN age INTEGER")
        self.assertIn("age INTEGER", self.schema.text())
        self.change("ALTER TABLE buyers RENAME COLUMN name TO full_name")
        text = self.schema.text()
        self.assertIn("full_name VARCHAR", text)
        self.assertNotIn("name is the full name", text)  # its column is gone
        self.change("CREATE TABLE cities(city TEXT)", 'DROP TABLE "order list"', "CREATE VIEW gold AS SELECT id FROM buyers WHERE level = 'Gold'")
        self.schema.refresh()
        self.assertEqual(set(self.schema.tables), {"buyers", "cities", "gold"})
        self.assertNotIn("Links", self.schema.text())

    def test_replaced_file_is_noticed(self):
        self.schema.text()
        other = self.folder / "other.db"
        self.change("CREATE TABLE planets(name TEXT)", path=other)
        os.replace(other, self.path)
        self.assertEqual(self.schema.text(), "planets(name TEXT)")

    def test_keeps_the_old_structure_when_reading_fails(self):
        before = self.schema.text()
        self.path.rename(self.folder / "moved.db")
        with self.assertRaises(DatabaseUnavailable):
            self.schema.refresh()
        (self.folder / "moved.db").rename(self.path)
        self.assertEqual(self.schema.text(), before)

    def test_bad_notes_file(self):
        for text in ("not json", "{}x", '[{"note": "no columns"}]', '["text"]'):
            self.notes.write_text(text)
            with self.subTest(text), self.assertRaises(SettingsError):
                Schema(self.db, self.notes).text()
        self.notes.unlink()
        self.assertIn("buyers(", Schema(self.db, self.notes).text())

    def test_other_pragmas_stay_blocked(self):
        for sql in ("PRAGMA writable_schema = 1", "PRAGMA user_version = 5", "PRAGMA query_only = 0"):
            with self.subTest(sql), self.assertRaises(QueryBlocked):
                self.db.query(sql)

    @unittest.skipUnless((ROOT / "data/jobs/jobs.db").exists(), "needs the jobs database")
    def test_jobs_database_matches_what_the_model_was_trained_on(self):
        with Database(Settings(ROOT / "data/jobs/jobs.db")) as db:
            self.assertEqual(Schema(db).text(), JOBS_SCHEMA)


if __name__ == "__main__":
    unittest.main()
