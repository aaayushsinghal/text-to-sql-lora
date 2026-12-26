import sqlite3

from scripts import stage16_row_limit as secondary
from text2sql.executor import execute_sql


def test_lossless_replay_is_scoped_and_preserves_bytes(tmp_path, monkeypatch):
    db = tmp_path / "mixed.sqlite"
    connection = sqlite3.connect(db)
    connection.execute("CREATE TABLE x (a TEXT)")
    connection.execute("INSERT INTO x VALUES (CAST(X'418142' AS TEXT))")
    connection.commit()
    connection.close()
    original = sqlite3.connect

    def replay(_):
        value, blob = execute_sql(db, "SELECT a, CAST(a AS BLOB) FROM x").rows[0]
        assert isinstance(value, str) and isinstance(blob, bytes)
        assert value.encode("utf-8", "surrogateescape") == blob == b"A\x81B"
        assert secondary.lossless_text(b"A\x82B") != value
        assert secondary.lossless_text("café".encode()) == "café"

    monkeypatch.setattr(secondary, "replay", replay)
    secondary.rescore(tmp_path)
    assert sqlite3.connect is original
