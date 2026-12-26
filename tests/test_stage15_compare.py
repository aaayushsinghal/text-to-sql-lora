"""Synthetic paired SQL outcomes, independent of model weights and Apple hardware."""

import pytest

from scripts.stage15_compare import KEYS, METRIC, cohort, exploratory_ids, index_reports
from text2sql.mac import IDENTITY

ROWS = [
    {"id": i, "db_id": db, "question": f"Question {i}", "query": f"SELECT {i}"}
    for i, db in enumerate(("a", "a", "a", "b"))
]
ADAPTERS = {"base": None, "pilot": "pilot-hash", "full": "full-hash"}


@pytest.fixture
def reports():
    result = {}
    for key in KEYS:
        model, mode = key.split("-")
        assisted = mode == "assisted"
        correct = {"base": {0, 3}, "pilot": {0, 1, 3}, "full": {0, 1, 2}}[model]
        if assisted:
            correct.add(3)
        details = []
        for r in ROWS:
            i = r["id"]
            raw = f"raw {model} {i}"
            changed = assisted and model == "full" and i == 3
            item = {
                "id": i,
                "db_id": r["db_id"],
                "question": r["question"],
                "gold_sql": r["query"],
                "predicted_sql": "SELECT 3" if changed else raw,
                "correct": i in correct,
                "status": "prediction_error" if model == "base" and i == 2 else "ok",
            }
            if assisted:
                item.update(
                    original_sql=raw, actions=["model retry"] if changed else []
                )
            details.append(item)
        result[key] = {
            "metric": METRIC,
            "split": "validation",
            "sample_ids": [0, 1, 2, 3],
            "prune": False,
            "repair": assisted,
            "manifest_sha256": "dataset",
            "source_sha256": {"stage15_run.py": "runner"},
            "base_sha256": {"model.safetensors": "weights"},
            "model": dict(
                **IDENTITY,
                quantized=True,
                backend="mlx-metal",
                device="Apple M5",
                packages={"mlx": "test"},
                generation={
                    "max_new_tokens": 256,
                    "do_sample": False,
                    "max_context": 4096,
                },
                adapter=model if model != "base" else None,
                adapter_sha256=ADAPTERS[model],
            ),
            "count": 4,
            "correct": len(correct),
            "accuracy": len(correct) / 4,
            "gold_errors": 0,
            "prediction_errors": int(model == "base"),
            "generation_errors": [],
            "details": details,
        }
    return result


def test_paired_database_outcomes(reports):
    indexed = index_reports(reports, ROWS, "dataset", ADAPTERS)
    group = cohort(indexed, range(4), draws=500)
    assert group == cohort(indexed, reversed(range(4)), draws=500)
    assert group["scores"]["base-raw"] == {
        "count": 4,
        "correct": 2,
        "accuracy": 0.5,
        "prediction_errors": 1,
        "executable_wrong": 1,
    }
    pair = group["pairs"]["full-raw_vs_base-raw"]
    assert (pair["gains"], pair["regressions"], pair["net"], pair["delta_pp"]) == (
        2,
        1,
        1,
        25,
    )
    assert pair["ci95_pp"] == pytest.approx([-100, 200 / 3])
    assert group["by_database"]["a"]["scores"]["full-raw"]["correct"] == 3
    assert group["pairs"]["full-assisted_vs_full-raw"]["gains"] == 1
    assert group["pairs"]["pilot-assisted_vs_pilot-raw"]["ci95_pp"] == [0, 0]


@pytest.mark.parametrize(
    "field,change",
    [
        ("metric", "another"),
        ("sample_ids", [0, 1, 2, 2]),
        ("manifest_sha256", "stale"),
        ("prune", True),
        ("split", "dev"),
        ("repair", False),
        ("count", 3),
        ("source_sha256", {"stage15_run.py": "changed"}),
        ("base_sha256", {}),
        ("generation_errors", [{"id": 2, "error": "failure"}]),
    ],
)
def test_inconsistent_report(reports, field, change):
    reports["full-assisted"][field] = change
    with pytest.raises(ValueError):
        index_reports(reports, ROWS, "dataset", ADAPTERS)


@pytest.mark.parametrize(
    "field,change", [("adapter_sha256", "pilot-hash"), ("generation", {}), ("bits", 4)]
)
def test_mismatched_model(reports, field, change):
    reports["full-raw"]["model"][field] = change
    with pytest.raises(ValueError):
        index_reports(reports, ROWS, "dataset", ADAPTERS)


@pytest.mark.parametrize(
    "field", ["id", "db_id", "question", "gold_sql", "original_sql", "status"]
)
def test_altered_alignment_or_first_attempt(reports, field):
    reports["pilot-assisted"]["details"][1][field] = "changed"
    with pytest.raises(ValueError):
        index_reports(reports, ROWS, "dataset", ADAPTERS)


def test_exclusion_of_prior_questions_and_same_db_sql():
    rows = [
        *ROWS,
        {**ROWS[0], "id": 4, "question": "Other", "query": " select  0;"},
        {**ROWS[2], "id": 5, "question": " QUESTION 0 ", "db_id": "b"},
        {**ROWS[3], "id": 6, "query": "select 0"},
    ]
    assert exploratory_ids(rows, {0}) == {1, 2, 3, 6}
