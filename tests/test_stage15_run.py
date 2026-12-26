"""Generation and scoring should keep the first attempt fixed for both variants."""

from unittest.mock import Mock

import pytest

from scripts import stage15_run as runner


def test_one_first_attempt_and_no_reference(monkeypatch):
    model = Mock()
    model.predict.return_value = "SELECT typoo FROM t"
    repair = Mock(return_value=("SELECT name FROM t", ["model retry"]))
    monkeypatch.setattr(runner, "improve_prediction", repair)
    result = runner.generate(model, "list names", {}, "db")
    model.predict.assert_called_once_with("list names", {}, False)
    repair.assert_called_once_with(
        model, "db", {}, "list names", model.predict.return_value
    )
    assert result == {
        "raw": "SELECT typoo FROM t",
        "assisted": "SELECT name FROM t",
        "actions": ["model retry"],
    }


def test_failure_stays_in_denominator():
    model = Mock()
    model.predict.side_effect = ValueError("context")
    outputs = [{"id": 1, **runner.generate(model, "query", {}, "db")}]
    rows = [
        {
            "id": 1,
            "db_id": "student_assessment",
            "question": "query",
            "query": "SELECT 1",
        }
    ]
    for variant in ("raw", "assisted"):
        scores = runner.score(rows, outputs, variant, {})
        assert scores["count"] == scores["prediction_errors"] == 1
        assert scores["correct"] == 0
        assert scores["generation_errors"] == [{"id": 1, "error": "context"}]


def test_raw_and_assisted_align():
    rows = [
        {
            "id": 3,
            "db_id": "student_assessment",
            "question": "query",
            "query": "SELECT 1",
        }
    ]
    outputs = [
        {"id": 3, "raw": "SELECT 2", "assisted": "SELECT 1", "actions": ["retry"]}
    ]
    first = runner.score(rows, outputs, "raw", {})
    second = runner.score(rows, outputs, "assisted", {})
    assert first["correct"] == 0 and second["correct"] == 1
    assert second["details"][0]["original_sql"] == first["details"][0]["predicted_sql"]
    outputs[0]["id"] = 7
    with pytest.raises(ValueError, match="alignment"):
        runner.score(rows, outputs, "raw", {})
