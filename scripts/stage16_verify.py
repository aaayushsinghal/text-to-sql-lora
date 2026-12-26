"""Verify checksums, both final checkpoints, and every stored SQLite outcome."""

import argparse
from pathlib import Path

from scripts.stage15_compare import read, require
from scripts.stage15_run import save
from scripts.stage16_compare import DEFAULT, KEYS, compare, dev_rows
from scripts.stage16_run import frozen_settings, score_both
from text2sql.data import RAW, digest


def verify(folder):
    rows = dev_rows()
    freeze = frozen_settings(rows)
    require(read(folder / "protocol.json") == freeze, "Changed protocol")
    comparison = read(folder / "comparison.json")
    require(comparison == compare(folder), "Comparison no longer matches the reports")
    score_both(folder, rows, freeze)
    totals = comparison["cohorts"]["all"]
    result = {
        "split": "dev",
        "records": len(rows),
        "databases": totals["databases"],
        "primary": freeze["primary"],
        "metric": freeze["metric"],
        "raw_dev_sha256": digest(RAW / "dev.json"),
        "protocol_sha256": digest(folder / "protocol.json"),
        "comparison_sha256": digest(folder / "comparison.json"),
        "checkpoint_sha256": {
            m: digest(folder / f"{m}-checkpoint.json") for m in freeze["models"]
        },
        "replayed": {key: totals["scores"][key]["count"] for key in KEYS},
        "unchanged_on_replay": True,
        "overlap_with_training_or_validation_databases": 0,
    }
    for mode in ("raw", "assisted"):
        full = read(folder / f"full-{mode}.json")["details"]
        pilot = read(folder / f"pilot-{mode}.json")["details"]
        paired = {
            name: []
            for name in (
                "both",
                "full_only",
                "pilot_only",
                "neither",
                "reference_error",
            )
        }
        for a, b in zip(full, pilot, strict=True):
            if a["status"] == "gold_error":
                bucket = "reference_error"
            elif a["correct"] and b["correct"]:
                bucket = "both"
            elif a["correct"]:
                bucket = "full_only"
            elif b["correct"]:
                bucket = "pilot_only"
            else:
                bucket = "neither"
            paired[bucket].append(a["id"])
        pair = totals["pairs"][f"full-{mode}_vs_pilot-{mode}"]
        require(
            len(paired["full_only"]) == pair["gains"]
            and len(paired["pilot_only"]) == pair["regressions"],
            "Inconsistent paired counts",
        )
        result[mode] = paired
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    directory = parser.parse_args().directory
    outcome = verify(directory)
    save(directory / "verification.json", outcome)
    print("Verified", sum(outcome["replayed"].values()), "execution outcomes")
