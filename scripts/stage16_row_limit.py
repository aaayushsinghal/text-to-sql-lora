"""Secondary check with a 25,000-row ceiling for every saved prediction and reference.

The frozen 10,000-row evaluator and the original reports remain unchanged.
"""

import argparse
import sqlite3
from pathlib import Path
from unittest.mock import patch

from scripts.stage15_compare import read, require
from scripts.stage15_run import save
from scripts.stage16_compare import DEFAULT, KEYS, analyze, dev_rows
from text2sql.data import database_path, digest
from text2sql.evaluate import equivalent
from text2sql.executor import SQLRejected, execute_sql, validate_sql

LIMIT = 25_000


def lossless_text(raw):
    """Make malformed UTF-8 reversible, keeping TEXT and BLOB distinct."""
    return raw.decode("utf-8", errors="surrogateescape")


def rescore(folder):
    # This standalone process uses the exact read-only executor. Limit the
    # change to SQLite text decoding for this check, restoring it on exit.
    connect = sqlite3.connect

    def lossless_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.text_factory = lossless_text
        return connection

    with patch.object(sqlite3, "connect", lossless_connect):
        return replay(folder)


def replay(folder):
    frozen = read(folder / "comparison.json")
    verification = read(folder / "verification.json")
    require(
        verification["comparison_sha256"] == digest(folder / "comparison.json"),
        "Run verification first",
    )
    reports = {}
    for key in KEYS:
        file = folder / f"{key}.json"
        require(frozen["report_sha256"][key] == digest(file), "Changed SQL")
        reports[key] = read(file)["details"]
    indexed = {k: {} for k in KEYS}
    affected = []
    for pos, row in enumerate(dev_rows()):
        i, db = row["id"], row["db_id"]
        path = database_path(db)
        gold = execute_sql(path, row["query"], max_rows=LIMIT)
        ordered = validate_sql(row["query"]).args.get("order") is not None
        outcomes = {}
        for key in KEYS:
            old = reports[key][pos]
            require(
                (old["id"], old["db_id"], old["gold_sql"]) == (i, db, row["query"]),
                "Question alignment changed",
            )
            try:
                pred = execute_sql(path, old["predicted_sql"], max_rows=LIMIT)
                result = {
                    "status": "ok",
                    "correct": equivalent(gold, pred, ordered),
                    "rows": len(pred.rows),
                }
            except SQLRejected as exc:
                result = {
                    "status": "prediction_error",
                    "correct": False,
                    "error": str(exc),
                }
            if not old.get("error", "").startswith("Result exceeds 10000 rows"):
                require(
                    (old["status"], old["correct"])
                    == (result["status"], result["correct"]),
                    f"Unexpected drift on {key} {i}",
                )
            indexed[key][i] = {"db_id": db, "id": i, **result}
            outcomes[key] = result
        if len(gold.rows) > 10000 or any(
            o.get("rows", 0) > 10000 for o in outcomes.values()
        ):
            affected.append(
                {
                    "id": i,
                    "db_id": db,
                    "reference_rows": len(gold.rows),
                    "identical_to_reference_sql": all(
                        reports[k][pos]["predicted_sql"] == row["query"] for k in KEYS
                    ),
                    "outcomes": outcomes,
                }
            )
    result = analyze(indexed)
    require(not result["reference_errors"], "Reference still failed")
    return {
        "purpose": "Sensitivity check only. Same predictions and read-only SQLite scoring with a 25,000-row limit and reversible UTF-8 surrogateescape decoding for every query.",
        "max_rows": LIMIT,
        "primary_comparison_sha256": verification["comparison_sha256"],
        "affected": affected,
        **result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    output = parser.parse_args().directory
    check = rescore(output)
    path = output / "row-limit-check.json"
    if path.exists():
        require(read(path) == check, "Changed secondary score")
    else:
        save(path, check)
    print(check["affected"])
    print(check["cohorts"]["all"]["scores"])
    print(check["cohorts"]["all"]["pairs"]["full-assisted_vs_pilot-assisted"])
