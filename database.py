"""Settings, connection and error handling for the jobs database.

Settings come from environment variables or the .env file (see .env.example).
The connection can only read: writing, attaching other files and changing settings are blocked.
"""

import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
READABLE_PRAGMAS = {"table_info", "foreign_key_list"}  # these only describe the structure
LARGEST_VALUE = 10_000_000  # bytes in one value, so a query can't fill the memory


class DatabaseError(Exception):
    """Any database problem. The message is safe to show to the user."""


class SettingsError(DatabaseError):
    """A setting is missing or wrong."""


class DatabaseUnavailable(DatabaseError):
    """The database can't be opened or read."""


class QueryBlocked(DatabaseError):
    """The query tried to do more than read."""


class QueryTimeout(DatabaseError):
    """The query took too long."""


class QueryFailed(DatabaseError):
    """The SQL is wrong."""


def read_env_file(path):
    """Read NAME=value lines. Blank lines and lines starting with # are skipped."""
    values = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return values
    except (OSError, UnicodeDecodeError) as problem:
        raise SettingsError(f"Can't read {path.name}.") from problem
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, equals, value = line.partition("=")
        if not equals or not name.strip():
            raise SettingsError(f"Line {number} of {path.name} should look like NAME=value.")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def whole_number(values, name, default, low, high):
    text = values.get(name) or str(default)
    if not text.isascii() or not text.isdigit() or not low <= int(text) <= high:
        raise SettingsError(f"{name} must be a whole number from {low} to {high}.")
    return int(text)


@dataclass(frozen=True)
class Settings:
    path: Path
    timeout: int = 20
    max_rows: int = 20

    @classmethod
    def load(cls, env_file=ROOT / ".env", environment=None):
        """Read the settings. Real environment variables win over the .env file."""
        environment = os.environ if environment is None else environment
        values = {**read_env_file(env_file), **{k: v for k, v in environment.items() if k.startswith("JOBS_DB_")}}
        path = Path(values.get("JOBS_DB_PATH") or "data/jobs/jobs.db").expanduser()
        return cls(
            path=path if path.is_absolute() else ROOT / path,
            timeout=whole_number(values, "JOBS_DB_TIMEOUT", 20, 1, 600),
            max_rows=whole_number(values, "JOBS_DB_MAX_ROWS", 20, 1, 1000),
        )


def only_reading(action, name, *_):
    """Tell SQLite which actions are allowed."""
    allowed = action in ALLOWED or (action == sqlite3.SQLITE_PRAGMA and name in READABLE_PRAGMAS)
    return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY


def open_read_only(path):
    """Open a SQLite file so that it can only be read. The caller closes it."""
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        con.execute("PRAGMA mmap_size=4294967296")
        con.text_factory = lambda b: b.decode("utf-8", "replace")
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LARGEST_VALUE)
        con.set_authorizer(only_reading)
    except BaseException:
        con.close()
        raise
    return con


class Database:
    """One read-only connection, opened when first needed and closed at the end.

    with Database(Settings.load()) as db:
        names, rows, more = db.query("SELECT COUNT(*) FROM jobs")
    """

    def __init__(self, settings):
        self.settings = settings
        self._con = None
        self._file = None  # tells us if the file was replaced by another one

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_):
        self.close()

    def connect(self):
        """Open the database if it isn't open or if its file was replaced. Check that it has a table."""
        path = self.settings.path
        if not path.is_file():
            self.close()
            raise DatabaseUnavailable(f"There is no database file at {path}. Check JOBS_DB_PATH.")
        details = path.stat()
        file = (details.st_dev, details.st_ino)
        if self._con is not None and file == self._file:
            return
        self.close()
        try:
            self._con, self._file = open_read_only(path), file
            empty = self._con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone() is None
        except sqlite3.Error as problem:
            self.close()
            raise self._explain(problem) from problem
        if empty:
            self.close()
            raise DatabaseUnavailable("This database has no tables. Check JOBS_DB_PATH.")

    def close(self):
        if self._con is not None:
            self._con.close()
            self._con = None

    def query(self, sql):
        """Run one SELECT. Return the column names, the rows and whether there were more rows."""
        most = self.settings.max_rows
        names, rows = self._run(sql, most + 1)
        return names, rows[:most], len(rows) > most

    def read(self, sql):
        """Run a small query of our own and return all its rows."""
        return self._run(sql, -1)[1]

    def _run(self, sql, most):
        self.connect()
        end = time.monotonic() + self.settings.timeout
        self._con.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)
        cursor = None
        try:
            cursor = self._con.execute(sql)
            if cursor.description is None:
                raise QueryFailed("There was no query to run.")
            rows = cursor.fetchall() if most < 0 else cursor.fetchmany(most)
            return [column[0] for column in cursor.description], rows
        except (sqlite3.Error, sqlite3.Warning, ValueError, UnicodeError) as problem:
            code = getattr(problem, "sqlite_errorcode", 0) & 0xFF
            if code == sqlite3.SQLITE_INTERRUPT and time.monotonic() <= end:
                raise KeyboardInterrupt from problem  # stopped by Control + C, not by the time limit
            error = self._explain(problem)
            if isinstance(error, DatabaseUnavailable):
                self.close()  # the next query opens a fresh connection
            raise error from problem
        finally:
            if cursor is not None:
                cursor.close()

    def _explain(self, problem):
        """Turn a SQLite error into one of ours, with a clear message."""
        code = getattr(problem, "sqlite_errorcode", 0) & 0xFF
        if code == sqlite3.SQLITE_INTERRUPT:
            return QueryTimeout(f"This query took longer than {self.settings.timeout} seconds, so it was stopped.")
        if code == sqlite3.SQLITE_AUTH:
            return QueryBlocked("Blocked. This tool can only read the data, not change it.")
        if code == sqlite3.SQLITE_TOOBIG:
            return QueryBlocked("Blocked. The query makes a value that is too big.")
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return DatabaseUnavailable("Another program is using the database. Try again in a moment.")
        if code in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT):
            return DatabaseUnavailable("The database file is damaged or isn't a SQLite database.")
        if code in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_IOERR, sqlite3.SQLITE_PERM):
            return DatabaseUnavailable("The database file can't be read. Check that it exists and that you have permission.")
        return QueryFailed(f"This SQL didn't work ({problem}).")
