"""Guard the reserved evaluation against accidental mixing and early scoring."""

from unittest.mock import Mock

import pytest

from scripts import stage16_run as run


def test_final_flag_is_explicit(monkeypatch):
    monkeypatch.setattr(
        run, "dev_rows", Mock(side_effect=AssertionError("Unexpected access"))
    )
    with pytest.raises(SystemExit) as error:
        run.main(["pilot"])
    assert error.value.code == 2


@pytest.mark.parametrize(
    "mode", ["duplicate", "order", "length", "changed", "missing", "invalid"]
)
def test_reject_bad_output(mode):
    rows = [{"id": i} for i in range(2)]
    outputs = [
        {"id": i, "raw": "SELECT 1", "assisted": "SELECT 1", "actions": []}
        for i in range(2)
    ]
    if mode == "duplicate":
        outputs[1]["id"] = 0
    elif mode == "order":
        outputs.reverse()
    elif mode == "length":
        outputs.append(outputs[1])
    elif mode == "changed":
        outputs[1]["assisted"] = "SELECT 2"
    elif mode == "missing":
        outputs.pop()
    else:
        outputs[1]["actions"] = None
    with pytest.raises(ValueError):
        run.check_outputs(outputs, rows, complete=True)


def test_missing_model_blocks_scoring(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "settings_for", lambda *_: {"split": "dev"})
    mock = Mock()
    monkeypatch.setattr(run, "score", mock)
    run.save(
        tmp_path / "pilot-checkpoint.json",
        {
            "settings": {"split": "dev"},
            "outputs": [{"id": 0, "raw": "s", "assisted": "s", "actions": []}],
        },
    )
    with pytest.raises(ValueError, match="Both models"):
        run.score_both(tmp_path, [{"id": 0}], {})
    mock.assert_not_called()


def test_validation_checkpoint_refused(tmp_path):
    run.save(
        tmp_path / "full-checkpoint.json",
        {"settings": {"split": "validation"}, "outputs": []},
    )
    with pytest.raises(ValueError, match="mismatched checkpoint"):
        run.checkpoint(tmp_path, "full", [{"id": 0}], {"split": "dev"})


def test_resume_does_not_regenerate_completed_items(tmp_path, monkeypatch):
    rows = [
        {"id": 1, "db_id": "one", "question": "First?", "query": "reference one"},
        {"id": 2, "db_id": "one", "question": "Second?", "query": "reference two"},
    ]
    settings = {"split": "dev", "model": {"device": "test"}}
    original = {"id": 1, "raw": "x", "assisted": "x", "actions": []}
    run.save(
        tmp_path / "full-checkpoint.json", {"settings": settings, "outputs": [original]}
    )
    monkeypatch.setattr(
        run, "MacPredictor", lambda *_: Mock(metadata=settings["model"])
    )
    monkeypatch.setattr(run, "PROCESSED", tmp_path)
    run.save(tmp_path / "schemas.json", {"one": {}})
    monkeypatch.setattr(run, "database_path", lambda db: db)
    model_call = Mock(return_value={"raw": "y", "assisted": "y", "actions": []})
    monkeypatch.setattr(run, "generate", model_call)
    run.collect(tmp_path, "full", rows, settings)
    assert model_call.call_count == 1
    assert model_call.call_args.args[1:] == ("Second?", {}, "one")
    completed = run.checkpoint(tmp_path, "full", rows, settings, complete=True)
    assert completed[0] == original
    assert completed[1]["raw"] == "y"
