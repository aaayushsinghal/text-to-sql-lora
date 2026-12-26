"""Data checks for local LoRA training. No GPU required."""

import json
import sqlite3

from text2sql import train_mac


def test_plan_validation_keeps_large_results(tmp_path, monkeypatch):
    database = tmp_path / "shop.sqlite"
    with sqlite3.connect(database) as con:
        con.execute("CREATE TABLE items (id INTEGER)")
        con.executemany("INSERT INTO items VALUES (?)", ((i,) for i in range(10_001)))
    monkeypatch.setattr(train_mac, "database_path", lambda _: database)
    rows = [
        {"id": 0, "db_id": "shop", "query": "SELECT id FROM items"},
        {"id": 1, "db_id": "shop", "query": "SELECT id FROM missing"},
        {"id": 2, "db_id": "shop", "query": "SELECT 1 ORDER BY 1 INTERSECT SELECT 2"},
    ]
    assert set(train_mac.invalid_targets(rows)) == {1, 2}


def test_filter_does_not_truncate_shuffled_rows(tmp_path, monkeypatch):
    rows = [{"id": i, "db_id": "shop"} for i in range(7)]
    (tmp_path / "train.json").write_text(json.dumps(rows))
    monkeypatch.setattr(train_mac, "PROCESSED", tmp_path)

    def tokenize(_tokenizer, row, _schema, _limit):
        assert row["id"] not in {1, 3}
        if row["id"] == 4:
            return None
        return {"input_ids": [1, 2, 3], "labels": [-100, -100, 3]}

    monkeypatch.setattr(train_mac, "training_example", tokenize)
    train, skipped = train_mac.examples(
        None, "train", 0, 3072, {"shop": {}}, exclude={1, 3}
    )
    assert sorted(i for i, _, _ in train) == [0, 2, 5, 6]
    assert skipped == [4]
    assert all(offset == 2 for _, _, offset in train)
