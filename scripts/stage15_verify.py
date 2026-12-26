"""Replay the stored SQL on SQLite, then check for drift against the earlier samples."""

import argparse
from pathlib import Path

from scripts.stage15_compare import KEYS, REPORTS, read, require
from scripts.stage15_run import DEFAULT, save, validation
from text2sql.data import RAW, digest
from text2sql.evaluate import evaluate

HISTORY = {
    "base-raw": ["mac-8bit-base-100"],
    "pilot-raw": ["mac-8bit-tuned-100", "mac-8bit-fresh-100"],
    "pilot-assisted": ["stage13-original100-with_retry", "stage13-fresh100-with_retry"],
}


def verify(directory):
    rows = validation()
    summary = read(directory / "comparison.json")
    replays = {}
    historical = {}
    for key in KEYS:
        file = directory / f"{key}.json"
        require(summary["report_sha256"][key] == digest(file), f"Changed report {key}")
        report = read(file)
        require(report["sample_ids"] == [row["id"] for row in rows], "ID mismatch")
        checkpoint = read(directory / f"{key.split('-')[0]}-checkpoint.json")
        variant = key.split("-")[1]
        require(len(checkpoint["outputs"]) == len(rows), "Checkpoint incomplete")
        for row, output in zip(report["details"], checkpoint["outputs"], strict=True):
            require(
                (row["id"], row["predicted_sql"]) == (output["id"], output[variant]),
                "Checkpoint mismatch",
            )
        replay = evaluate(rows, [d["predicted_sql"] for d in report["details"]], RAW)

        def outcomes(data):
            return [(d["id"], d["status"], d["correct"]) for d in data["details"]]

        require(outcomes(replay) == outcomes(report), f"Scoring drift on {key}")
        replays[key] = {
            k: replay[k]
            for k in ("count", "correct", "gold_errors", "prediction_errors")
        }
        print(key, replays[key], flush=True)
        current = {r["id"]: r for r in report["details"]}
        for old in HISTORY.get(key, []):
            prior = read(REPORTS / f"{old}.json")
            require(
                prior["manifest_sha256"] == report["manifest_sha256"]
                and prior["model"].get("adapter_sha256")
                == report["model"].get("adapter_sha256"),
                "Different dataset or adapter",
            )
            pairs = [(d, current[d["id"]]) for d in prior["details"]]
            require(
                all(
                    all(a[f] == b[f] for f in ("db_id", "question", "gold_sql"))
                    for a, b in pairs
                ),
                "History row mismatch",
            )
            historical[old] = {
                "report": key,
                "count": len(pairs),
                "previous_matches": prior["correct"],
                "now_matches": sum(b["correct"] for _, b in pairs),
                "sql_changed_ids": [
                    a["id"]
                    for a, b in pairs
                    if a["predicted_sql"] != b["predicted_sql"]
                ],
                "outcome_changed_ids": [
                    a["id"]
                    for a, b in pairs
                    if (a["correct"], a["status"]) != (b["correct"], b["status"])
                ],
            }
    return {"replay": replays, "historical": historical}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    folder = parser.parse_args().directory
    save(folder / "verification.json", verify(folder))
