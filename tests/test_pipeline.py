import sqlite3
from unittest.mock import Mock

import pytest

from text2sql.data import database_path, split_by_database
from text2sql.evaluate import equivalent, evaluate
from text2sql.executor import Result, SQLRejected, execute_sql
from text2sql.prompts import messages, training_example
from text2sql.schema import extract_schema, prune_schema, render_schema


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "database/shop/shop.sqlite"
    p.parent.mkdir(parents=True)
    with sqlite3.connect(p) as c:
        c.executescript(
            'CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE orders(id INTEGER, customer_id INTEGER REFERENCES customers(id), amount REAL); INSERT INTO customers VALUES (1,"Ada"),(2,"Lin"); INSERT INTO orders VALUES (1,1,10),(2,1,10),(3,2,20);'
        )
    return p


def test_split():
    rows = [{"db_id": str(i // 3), "id": i} for i in range(60)]
    a, b = split_by_database(rows)
    assert not {r["db_id"] for r in a} & {r["db_id"] for r in b}
    assert len(a) + len(b) == len(rows)
    assert (a, b) == split_by_database(rows)


def test_schema(db):
    s = extract_schema(db)
    assert s["orders"]["foreign_keys"][0]["table"] == "customers"
    assert 'CREATE TABLE "orders"' in render_schema(s)
    assert prune_schema(s, "unrelated gibberish", 1) == s
    assert "orders" in prune_schema(s, "orders", 1)


def test_read_and_cte(db):
    assert execute_sql(db, "SELECT sum(amount) FROM orders").rows == [(40.0,)]
    assert execute_sql(
        db, "WITH x AS (SELECT * FROM orders) SELECT count(*) FROM x"
    ).rows == [(3,)]
    assert execute_sql(db, "SELECT 'drop table orders' AS text").rows == [
        ("drop table orders",)
    ]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM orders",
        "DROP TABLE orders",
        "INSERT INTO orders VALUES (4,1,3)",
        "UPDATE orders SET amount=1",
        'ATTACH DATABASE ":memory:" AS x',
        "PRAGMA table_info(orders)",
        "SELECT 1; SELECT 2",
        "SELECT load_extension('/tmp/evil')",
        "SELECT writefile('/tmp/evil','x')",
        "WITH x AS (SELECT 1) DELETE FROM orders",
        "SELECT * INTO copied FROM orders",
        "CREATE TEMP TABLE t(x)",
        'VACUUM INTO "/tmp/copied.sqlite"',
    ],
)
def test_reject(db, sql):
    before = db.read_bytes()
    with pytest.raises((SQLRejected, ValueError)):
        execute_sql(db, sql)
    assert db.read_bytes() == before


def test_limits(db):
    with pytest.raises(SQLRejected, match="exceeds"):
        execute_sql(db, "SELECT * FROM orders", max_rows=2)
    with pytest.raises(SQLRejected, match="interrupted"):
        execute_sql(
            db,
            "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x) SELECT sum(n) FROM x",
            timeout=0.01,
        )
    with pytest.raises(SQLRejected):
        execute_sql(db, "SELECT missing FROM orders")


def test_comparison():
    assert equivalent(
        Result(["a"], [(1,), (2,), (1,)]), Result(["b"], [(2,), (1,), (1,)])
    )
    assert not equivalent(Result(["a"], [(1,), (1,)]), Result(["b"], [(1,)]))
    assert not equivalent(
        Result(["a"], [(1,), (2,)]), Result(["b"], [(2,), (1,)]), True
    )
    assert not equivalent(Result(["a", "b"], [(1, 2)]), Result(["b", "a"], [(2, 1)]))


def test_evaluator(db):
    rows = [
        {
            "id": 0,
            "db_id": "shop",
            "question": "count",
            "query": "SELECT count(*) FROM orders",
        },
        {
            "id": 1,
            "db_id": "shop",
            "question": "ordered",
            "query": "SELECT amount FROM orders ORDER BY amount",
        },
    ]
    r = evaluate(
        rows,
        ["SELECT 3", "SELECT amount FROM orders ORDER BY amount DESC"],
        db.parents[2],
    )
    assert r["correct"] == 1 and r["accuracy"] == 0.5
    r = evaluate(rows, ["DROP TABLE orders", "SELECT 1"], db.parents[2])
    assert r["prediction_errors"] == 1
    with pytest.raises(ValueError):
        evaluate(rows, [], db.parents[2])


def test_path(db):
    assert database_path("shop", db.parents[2]) == db
    with pytest.raises(ValueError):
        database_path("../secret", db.parents[2])
    with pytest.raises(FileNotFoundError):
        database_path("missing", db.parents[2])


def test_prompt_no_gold(db):
    msg = messages("Count orders", extract_schema(db))
    assert [m["role"] for m in msg] == ["system", "user"]
    assert "SELECT count" not in msg[1]["content"]


def test_real_template_and_mask():
    # Real cached tokenizer: integration test is enabled after model download.
    from text2sql.inference import load_tokenizer

    try:
        tokenizer = load_tokenizer(local_only=True)
    except OSError:
        pytest.skip("Tokenizer not cached")
    row = {"question": "How many?", "query": "SELECT 1"}
    e = training_example(tokenizer, row, {}, 2048)
    assert e and -100 in e["labels"]
    answer = [x for x in e["labels"] if x != -100]
    assert "SELECT 1" in tokenizer.decode(answer)
    assert training_example(tokenizer, row, {}, 2) is None


def test_ui_read_and_rejection(db, tmp_path, monkeypatch):
    from text2sql import ui

    monkeypatch.setattr(ui, "PROCESSED", tmp_path / "missing")
    app = ui.build_demo()
    run = next(f.fn for f in app.fns.values() if f.name == "run")
    before = db.read_bytes()
    table, status = run(None, str(db), "SELECT count(*) FROM orders WHERE amount > 5")
    assert status == "1 rows returned."
    assert table.value["data"] == [[3]]
    table, status = run(None, str(db), "DROP TABLE orders")
    assert status.startswith("Query rejected:")
    assert table.value["data"] == []
    assert db.read_bytes() == before
    assert "Open a SQLite file first" in run(None, None, "SELECT 1")[1]


def test_own_file_must_be_sqlite(db, tmp_path):
    from text2sql.data import sqlite_file

    assert sqlite_file(db) == db.resolve()
    fake = tmp_path / "notes.db"
    fake.write_text("hello")
    with pytest.raises(ValueError, match="not a SQLite"):
        sqlite_file(fake)
    with pytest.raises(FileNotFoundError):
        sqlite_file(tmp_path / "missing.db")


def test_adapter_loading_path(tmp_path, monkeypatch):
    # A tiny randomly initialized adapter verifies save/load plumbing only; no training.
    import copy

    import transformers
    from peft import LoraConfig, get_peft_model

    from text2sql.inference import Predictor

    config = transformers.Qwen2Config(
        vocab_size=151936,
        hidden_size=16,
        intermediate_size=32,
        num_hidden_layers=1,
        num_attention_heads=2,
        num_key_value_heads=1,
    )
    base = transformers.Qwen2ForCausalLM(config)
    adapter = get_peft_model(
        copy.deepcopy(base),
        LoraConfig(r=2, target_modules=["q_proj", "v_proj"], task_type="CAUSAL_LM"),
    )
    adapter.save_pretrained(tmp_path / "adapter")
    monkeypatch.setattr(
        transformers.AutoModelForCausalLM,
        "from_pretrained",
        lambda *a, **k: copy.deepcopy(base),
    )
    monkeypatch.setattr("text2sql.inference.load_tokenizer", lambda *a: Mock())
    loaded = Predictor(str(tmp_path / "adapter"))
    assert loaded.metadata["adapter"] == str(tmp_path / "adapter")
    assert not any(p.requires_grad for p in loaded.model.parameters())
    assert (tmp_path / "adapter/adapter_model.safetensors").exists()


def test_fk_bridge_and_composite_key():
    s = {
        "alpha": {
            "columns": [{"name": "a", "type": "INTEGER", "pk": 1}],
            "foreign_keys": [],
        },
        "bridge": {
            "columns": [
                {"name": "a", "type": "INTEGER", "pk": 1},
                {"name": "z", "type": "INTEGER", "pk": 2},
            ],
            "foreign_keys": [
                {"table": "alpha", "from": "a", "to": "a"},
                {"table": "zeta", "from": "z", "to": "z"},
            ],
        },
        "zeta": {
            "columns": [{"name": "z", "type": "INTEGER", "pk": 1}],
            "foreign_keys": [],
        },
        "unrelated": {"columns": [], "foreign_keys": []},
    }
    assert set(prune_schema(s, "alpha zeta", 2)) == {"alpha", "bridge", "zeta"}
    assert 'PRIMARY KEY ("a", "z")' in render_schema(s)


def test_evaluator_errors(db):
    rows = [
        {
            "id": 0,
            "db_id": "shop",
            "question": "bad gold",
            "query": "SELECT missing FROM orders",
        }
    ]
    result = evaluate(rows, ["SELECT 1"], db.parents[2])
    assert (
        result["gold_errors"] == 1 and result["count"] == 1 and result["accuracy"] == 0
    )


def test_report_comparison_rejects_mismatches():
    import copy

    from scripts.compare_reports import compare

    r = {
        "metric": "local_execution_agreement",
        "split": "validation",
        "sample_ids": [1, 2],
        "manifest_sha256": "x",
        "prune": False,
        "model": {
            "model": "qwen",
            "revision": "x",
            "device": "mps",
            "quantized": False,
            "generation": {},
            "packages": {},
            "adapter": None,
        },
        "count": 2,
        "correct": 1,
        "accuracy": 0.5,
        "gold_errors": 0,
        "prediction_errors": 0,
    }
    a = copy.deepcopy(r)
    a["model"]["adapter"] = "adapter"
    assert compare(r, a)["adapter"]["accuracy"] == 0.5
    a["sample_ids"] = [2, 1]
    with pytest.raises(ValueError, match="sample_ids"):
        compare(r, a)


def test_manifest_tampering(db, tmp_path):
    from text2sql.data import digest, verify_prepared, write_json

    raw = tmp_path
    processed = tmp_path / "processed"
    processed.mkdir()
    source = raw / "source.json"
    source.write_text("[]")
    rows = processed / "train.json"
    rows.write_text("[]")
    write_json(
        processed / "manifest.json",
        {
            "raw_sha256": {"source.json": digest(source)},
            "processed_sha256": {"train.json": digest(rows)},
            "database_sha256": {"shop": digest(db)},
        },
    )
    verify_prepared(raw, processed)
    rows.write_text("[1]")
    with pytest.raises(ValueError, match="Dataset changed"):
        verify_prepared(raw, processed)
