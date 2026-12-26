"""Verify the full Mac run, its training split and a local inference smoke test."""

import json
import math
import random

from text2sql.data import PROCESSED, RAW, ROOT, digest, verify_prepared, write_json
from text2sql.evaluate import evaluate
from text2sql.mac import MacPredictor
from text2sql.train_mac import invalid_targets

FULL = ROOT / "models/mac-8bit-full"
PILOT = ROOT / "models/mac-8bit-pilot"
REPORTS = ROOT / "reports"


def read(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_selection(run):
    verify_prepared()
    train = read(PROCESSED / "train.json")
    validation = read(PROCESSED / "validation.json")
    pilot = read(PILOT / "run.json")
    require(
        run["manifest_sha256"]
        == pilot["manifest_sha256"]
        == digest(PROCESSED / "manifest.json"),
        "Changed dataset",
    )
    require(run["base"] == pilot["base"] and run["base"]["bits"] == 8, "Wrong base")
    require(
        digest(PILOT / "adapters.safetensors")
        == pilot["adapter_sha256"]
        == read(REPORTS / "mac-8bit-full-launch.json")["pilot_sha256"],
        "Pilot changed",
    )
    require(
        run["validation_ids"] == pilot["validation_ids"], "Different monitoring set"
    )
    require(
        not {r["db_id"] for r in train} & {r["db_id"] for r in validation},
        "Database overlap",
    )
    excluded = invalid_targets(train)
    require(
        set(excluded)
        == {3153, 4513, 4514}
        == {int(i) for i in run["excluded_invalid_targets"]},
        "Different exclusions",
    )
    random.Random(run["seed"]).shuffle(train)
    selected = [r["id"] for r in train if r["id"] not in excluded]
    require(
        len(set(selected)) == len(selected) == 5967 and run["train_ids"] == selected,
        "Wrong selection",
    )
    require(
        not run["skipped_long_ids_before_cutoff"]
        and run["max_observed_length"] <= run["max_length"] == 3072,
        "Unexpected length filtering",
    )
    return validation


def main():
    import mlx.core as mx

    run = read(FULL / "run.json")
    validation = verify_selection(run)
    require(
        run["updates"] == math.ceil(len(run["train_ids"]) / run["batch_size"]) == 1492,
        "Missing updates",
    )
    require(
        [d["examples"] for d in run["history"]] == [*range(20, 5967, 20), 5967],
        "Missing training history",
    )
    require(
        all(
            math.isfinite(x)
            for x in [
                run["initial_validation_loss"],
                run["final_validation_loss"],
                *[d["train_loss"] for d in run["history"]],
            ]
        ),
        "Non-finite loss",
    )
    weights = mx.load(str(FULL / "adapters.safetensors"))
    require(
        len(weights) == 32
        and sum(w.size for w in weights.values())
        == run["trainable_parameters"]
        == 311296,
        "Missing tensors",
    )
    require(
        all(mx.all(mx.isfinite(w)).item() for w in weights.values()),
        "Non-finite weights",
    )
    require(
        run["adapter_sha256"] != read(PILOT / "run.json")["adapter_sha256"],
        "Unexpected pilot weights",
    )
    model = MacPredictor(FULL)
    schemas = read(PROCESSED / "schemas.json")
    # Use three previously reviewed cases only. No official dev examples.
    by_id = {r["id"]: r for r in validation}
    rows = [by_id[i] for i in (61, 3750, 1790)]
    generated = [model.predict(row["question"], schemas[row["db_id"]]) for row in rows]
    smoke = evaluate(rows, generated, RAW)
    result = {
        "purpose": "Full training integrity and raw inference smoke test on three known cases. No benchmark.",
        "model": model.metadata,
        "examples": len(run["train_ids"]),
        "updates": run["updates"],
        "initial_validation_loss": run["initial_validation_loss"],
        "final_validation_loss": run["final_validation_loss"],
        "monitor_examples": len(run["validation_ids"]),
        "seconds": run["seconds"],
        "peak_gb": max(item["peak_gb"] for item in run["history"]),
        "pilot_preserved": True,
        "all_weights_verified": True,
        "smoke": smoke,
    }
    write_json(REPORTS / "mac-8bit-full-verified.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
