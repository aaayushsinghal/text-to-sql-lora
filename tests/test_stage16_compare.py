"""Small synthetic dev comparisons. No model, SQLite or official data required."""

import pytest

from scripts.stage16_compare import KEYS, METRIC, analyze, index_reports
from text2sql.mac import IDENTITY

ROWS = [
    {"id": i, "db_id": db, "question": f"Question {i}", "query": f"SELECT {i}"}
    for i, db in enumerate(("a", "a", "a", "b", "b"))
]
ADAPTERS = {"pilot": "pilot-hash", "full": "full-hash"}


@pytest.fixture
def reports():
    result = {}
    for key in KEYS:
        model, mode = key.split("-")
        assisted = mode == "assisted"
        matches = {0, 3} if model == "pilot" else {0, 1, 2}
        if assisted:
            matches.add(3)
        details = []
        for r in ROWS:
            i = r["id"]
            raw = f"sql {model} {i}"
            changed = assisted and model == "full" and i == 3
            item = {
                "id": i,
                "db_id": r["db_id"],
                "question": r["question"],
                "gold_sql": r["query"],
                "predicted_sql": "SELECT 3" if changed else raw,
                "correct": i in matches,
                "status": "ok",
            }
            if i == 4:
                item.update(status="gold_error", error="Reference query failed")
            if i == 2 and model == "pilot":
                item.update(status="prediction_error", error="Unknown column")
            if assisted:
                item.update(
                    original_sql=raw, actions=["model retry"] if changed else []
                )
            details.append(item)
        result[key] = {
            "metric": METRIC,
            "split": "dev",
            "sample_ids": list(range(5)),
            "prune": False,
            "repair": assisted,
            "manifest_sha256": "dataset",
            "source_sha256": {"stage16_run.py": "runner"},
            "base_sha256": {"model.safetensors": "weights"},
            "model": {
                **IDENTITY,
                "backend": "mlx-metal",
                "quantized": True,
                "device": "Apple M5",
                "packages": {"mlx": "test"},
                "generation": {
                    "do_sample": False,
                    "max_context": 4096,
                    "max_new_tokens": 256,
                },
                "adapter": f"models/mac-8bit-{model}",
                "adapter_sha256": ADAPTERS[model],
            },
            "count": 5,
            "correct": len(matches),
            "accuracy": len(matches) / 5,
            "gold_errors": 1,
            "prediction_errors": int(model == "pilot"),
            "generation_errors": [],
            "details": details,
        }
    return result


def checked(reports):
    return index_reports(reports, ROWS, "dataset", ADAPTERS)


def test_reference_errors_and_paired_intervals(reports):
    indexed = checked(reports)
    result = analyze(indexed, draws=500)
    assert analyze(indexed, draws=500) == result
    assert result["reference_errors"] == [
        {"id": 4, "db_id": "b", "error": "Reference query failed"}
    ]
    all_rows = result["cohorts"]["all"]
    assert all_rows["scores"]["pilot-raw"] == {
        "count": 5,
        "correct": 2,
        "accuracy": 0.4,
        "gold_errors": 1,
        "prediction_errors": 1,
        "executable_wrong": 1,
    }
    assert all_rows["scores"]["full-assisted"]["accuracy"] == 0.8
    assert all_rows["pairs"]["full-assisted_vs_full-raw"]["gains"] == 1
    assert all_rows["by_database"]["b"]["scores"]["full-raw"]["gold_errors"] == 1
    pair = all_rows["pairs"]["full-raw_vs_pilot-raw"]
    assert (pair["gains"], pair["regressions"], pair["net"], pair["delta_pp"]) == (
        2,
        1,
        1,
        20,
    )
    assert pair["ci95_pp"] == pytest.approx([-50, 200 / 3])
    restricted = result["cohorts"]["scorable"]
    assert restricted["sample_ids"] == [0, 1, 2, 3]
    assert restricted["scores"]["full-assisted"]["accuracy"] == 1
    assert restricted["scores"]["pilot-raw"]["prediction_errors"] == 1
    assert restricted["pairs"]["full-raw_vs_pilot-raw"]["ci95_pp"] == pytest.approx(
        [-100, 200 / 3]
    )


def test_no_unnecessary_secondary_cohort(reports):
    for report in reports.values():
        report["gold_errors"] = 0
        report["details"][4]["status"] = "ok"
        del report["details"][4]["error"]
    result = analyze(checked(reports), draws=50)
    assert result["reference_errors"] == []
    assert set(result["cohorts"]) == {"all"}


def test_inconsistent_reference_rejected(reports):
    report = reports["full-raw"]
    report["details"][4]["status"] = "ok"
    report["gold_errors"] = 0
    with pytest.raises(ValueError, match="inconsistent reference"):
        checked(reports)


@pytest.mark.parametrize(
    "field,value",
    [
        ("split", "validation"),
        ("metric", "other"),
        ("sample_ids", [1, 0, 2, 3, 4]),
        ("manifest_sha256", "stale"),
        ("prune", True),
        ("repair", False),
        ("count", 4),
        ("accuracy", 1.0),
        ("gold_errors", 2),
        ("source_sha256", {"stage16_run.py": "changed"}),
        ("base_sha256", {}),
        ("generation_errors", [{"id": 2}]),
    ],
)
def test_report_mismatch(reports, field, value):
    reports["full-assisted"][field] = value
    with pytest.raises(ValueError):
        checked(reports)


@pytest.mark.parametrize(
    "field,value",
    [
        ("bits", 4),
        ("generation", {}),
        ("packages", {}),
        ("adapter_sha256", "pilot-hash"),
        ("adapter", "models/mac-8bit-pilot"),
    ],
)
def test_model_mismatch(reports, field, value):
    reports["full-raw"]["model"][field] = value
    with pytest.raises(ValueError):
        checked(reports)


@pytest.mark.parametrize(
    "field",
    [
        "id",
        "db_id",
        "question",
        "gold_sql",
        "original_sql",
        "status",
        "actions",
        "predicted_sql",
    ],
)
def test_broken_pairing(reports, field):
    reports["pilot-assisted"]["details"][1][field] = "altered"
    with pytest.raises(ValueError):
        checked(reports)
