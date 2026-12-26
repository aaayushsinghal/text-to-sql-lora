"""Check that the dev review exposes outcomes and safely displays SQL."""

from scripts.stage16_report import case, results


def test_review_escapes_and_tags_paired_repair():
    original = {
        "question": "How many values are < 3?",
        "db_id": "shop",
        "id": 0,
        "correct": False,
        "status": "prediction_error",
        "error": "bad field",
        "predicted_sql": "SELECT bad FROM shop",
        "gold_sql": "SELECT '<tag>'",
    }
    repaired = {
        **original,
        "status": "ok",
        "predicted_sql": "SELECT '<tag>'",
        "correct": True,
        "actions": ["model retry"],
    }
    html = case(
        {
            "full-raw": original,
            "full-assisted": repaired,
            "pilot-raw": original,
            "pilot-assisted": original,
        },
        "full_only",
    )
    assert 'data-tags="full_only full_fixed"' in html
    assert "&lt;tag&gt;" in html and "<tag>" not in html
    assert "After model retry" in html and "bad field" in html


def test_main_table_never_drops_reference_errors():
    scores = {}
    pairs = {}
    for m in ("pilot", "full"):
        scores[f"{m}-raw"] = {
            "count": 4,
            "correct": 1,
            "accuracy": 0.25,
            "gold_errors": 1,
        }
        scores[f"{m}-assisted"] = {
            "count": 4,
            "correct": 2,
            "accuracy": 0.5,
            "gold_errors": 1,
        }
        pairs[f"{m}-assisted_vs_{m}-raw"] = {
            "gains": 1,
            "regressions": 0,
            "delta_pp": 25,
        }
    html = results({"count": 4, "scores": scores, "pairs": pairs})
    assert html.count("50.00%") == 2 and html.count("(2/4)") == 2
