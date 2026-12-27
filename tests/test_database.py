"""Run: .venv-v1/bin/python -m unittest discover tests"""

import os
import signal
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database import (
    ROOT,
    Database,
    DatabaseUnavailable,
    QueryBlocked,
    QueryFailed,
    QueryTimeout,
    Settings,
    SettingsError,
)

ENDLESS = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT COUNT(*) FROM n"


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "jobs #1.db"  # a name with special characters
        con = sqlite3.connect(self.path)
        con.execute("CREATE TABLE jobs(id INTEGER, country TEXT)")
        con.executemany("INSERT INTO jobs VALUES (?, ?)", [(i, "India") for i in range(30)])
        con.commit()
        con.close()

    def open(self, **changes):
        db = Database(Settings(**{"path": self.path, "timeout": 1, "max_rows": 5, **changes}))
        self.addCleanup(db.close)
        return db

    # settings
    def test_default_settings(self):
        settings = Settings.load(self.folder / "none", {})
        self.assertEqual((settings.path, settings.timeout, settings.max_rows), (ROOT / "data/jobs/jobs.db", 20, 20))

    def test_environment_wins_over_env_file(self):
        env = self.folder / ".env"
        env.write_text('# note\n\nJOBS_DB_PATH="/tmp/a b.db"\nJOBS_DB_TIMEOUT=5\nJOBS_DB_MAX_ROWS=7\n')
        settings = Settings.load(env, {"JOBS_DB_TIMEOUT": "9"})
        self.assertEqual((settings.path, settings.timeout, settings.max_rows), (Path("/tmp/a b.db"), 9, 7))

    def test_wrong_settings_are_refused(self):
        for value in ("0", "-1", "abc", "1.5", "99999", "²"):
            with self.subTest(value), self.assertRaises(SettingsError):
                Settings.load(self.folder / "none", {"JOBS_DB_TIMEOUT": value})
        env = self.folder / ".env"
        env.write_text("no equals sign")
        with self.assertRaises(SettingsError):
            Settings.load(env, {})

    # connection
    def test_query_and_row_limit(self):
        with self.open() as db:
            self.assertEqual(db.query("SELECT COUNT(*) AS n FROM jobs"), (["n"], [(30,)], False))
            names, rows, more = db.query("SELECT * FROM jobs")
            self.assertEqual((names, len(rows), more), (["id", "country"], 5, True))

    def test_connection_is_reused_then_closed(self):
        with self.open() as db:
            first = db._con
            db.query("SELECT 1")
            self.assertIs(db._con, first)
        self.assertIsNone(db._con)
        with self.assertRaises(sqlite3.ProgrammingError):
            first.execute("SELECT 1")

    def test_closed_after_an_error_inside_with(self):
        with self.assertRaises(RuntimeError), self.open() as db:
            raise RuntimeError
        self.assertIsNone(db._con)

    def test_opens_again_after_closing(self):
        db = self.open()
        db.query("SELECT 1")
        db.close()
        self.assertEqual(db.query("SELECT 2")[1], [(2,)])

    def test_missing_wrong_and_empty_files(self):
        wrong, empty = self.folder / "wrong.db", self.folder / "empty.db"
        wrong.write_text("this is not a database" * 100)
        empty.touch()
        for path in (self.folder / "missing.db", self.folder, wrong, empty):
            with self.subTest(path.name), self.assertRaises(DatabaseUnavailable):
                self.open(path=path).connect()
        self.assertFalse((self.folder / "missing.db").exists())

    def test_unreadable_file(self):
        self.path.chmod(0)
        self.addCleanup(self.path.chmod, 0o600)
        with self.assertRaises(DatabaseUnavailable):
            self.open().connect()

    def test_locked_database_recovers(self):
        other = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(other.close)
        db = self.open()
        db.connect()
        other.execute("BEGIN EXCLUSIVE")
        with self.assertRaises(DatabaseUnavailable):
            db.query("SELECT COUNT(*) FROM jobs")
        other.execute("ROLLBACK")
        self.assertEqual(db.query("SELECT COUNT(*) FROM jobs")[1], [(30,)])

    # queries
    def test_only_reading_is_allowed(self):
        before = self.path.read_bytes()
        for sql in (
            "DELETE FROM jobs", "DROP TABLE jobs", "UPDATE jobs SET id = 1", "INSERT INTO jobs VALUES (1, 'x')",
            "CREATE TABLE t(a)", f"ATTACH '{self.folder / 'new.db'}' AS other", "PRAGMA journal_mode = DELETE", "VACUUM", "BEGIN",
        ):
            with self.subTest(sql), self.open() as db, self.assertRaises(QueryBlocked):
                db.query(sql)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse((self.folder / "new.db").exists())

    def test_wrong_sql(self):
        with self.open() as db:
            for sql in ("", "-- nothing", "SELEC 1", "SELECT nope FROM jobs", "SELECT 1; DROP TABLE jobs", "SELECT load_extension('x')", "SELECT 1\0"):
                with self.subTest(sql), self.assertRaises(QueryFailed):
                    db.query(sql)
            self.assertEqual(db.query("SELECT 1")[1], [(1,)])  # still works afterwards

    def test_slow_and_huge_queries_are_stopped(self):
        with self.open() as db:
            with self.assertRaises(QueryTimeout):
                db.query(ENDLESS)
            with self.assertRaises(QueryBlocked):
                db.query("SELECT zeroblob(900000000)")
            self.assertEqual(db.query("SELECT 1")[1], [(1,)])

    def test_control_c_stops_a_query(self):
        old = signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, old)
        with self.open(timeout=20) as db:
            timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGINT))
            timer.start()
            start = time.monotonic()
            with self.assertRaises(KeyboardInterrupt):
                db.query(ENDLESS)
            self.assertLess(time.monotonic() - start, 5)
            self.assertEqual(db.query("SELECT 1")[1], [(1,)])


if __name__ == "__main__":
    unittest.main()
