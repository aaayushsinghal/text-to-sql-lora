"""Frozen offline Spider dev comparison. Generate both runs before scoring either."""

import argparse
import sys
import time
from pathlib import Path

from scripts.stage15_compare import require
from scripts.stage15_run import ADAPTERS, generate, read, save, score, sha
from scripts.stage16_compare import DEFAULT, MODELS, REPORTS, dev_rows
from text2sql.data import PROCESSED, RAW, ROOT, database_path, digest, load_records
from text2sql.mac import BASE, MacPredictor


def frozen_settings(rows):
    previous = read(REPORTS / "stage15/comparison.json")
    manifest = digest(PROCESSED / "manifest.json")
    require(
        previous["manifest_sha256"] == manifest
        and rows == load_records(RAW / "dev.json"),
        "Dataset mismatch",
    )
    files = previous["source_sha256"]
    require(
        all(
            sha(ROOT / ("scripts" if f.startswith("stage") else "text2sql") / f) == h
            for f, h in files.items()
        ),
        "Stage 15 inference or scoring code changed",
    )
    require(
        all(sha(BASE / f) == value for f, value in previous["base_sha256"].items()),
        "Base model changed",
    )
    source = {
        **files,
        **{
            name: sha(ROOT / "scripts" / name)
            for name in ("stage16_run.py", "stage16_compare.py", "stage15_compare.py")
        },
    }
    models = {}
    configs = {}
    for name in MODELS:
        ref = REPORTS / f"stage15/{name}-assisted.json"
        require(
            digest(ref) == previous["report_sha256"][f"{name}-assisted"],
            "Stage 15 report changed",
        )
        models[name] = read(ref)["model"]
        require(
            models[name]["adapter_sha256"]
            == digest(ADAPTERS[name] / "adapters.safetensors"),
            "Adapter changed",
        )
        configs[name] = digest(ADAPTERS[name] / "adapter_config.json")
    return {
        "base_sha256": previous["base_sha256"],
        "source_sha256": source,
        "manifest_sha256": manifest,
        "split": "dev",
        "prune": False,
        "sample_ids": [row["id"] for row in rows],
        "models": models,
        "adapter_config_sha256": configs,
        "chat_template_sha256": sha(BASE / "chat_template.jinja"),
        "primary": "assisted",
        "metric": "local_execution_agreement",
        "denominator": len(rows),
        "reference_error_policy": "Count as a miss for both. Also show the scorable subset if needed.",
    }


def check_outputs(outputs, rows, *, complete=False):
    require(
        [x["id"] for x in outputs] == [r["id"] for r in rows[: len(outputs)]]
        and len(outputs) <= len(rows),
        "Wrong order or IDs",
    )
    if complete:
        require(len(outputs) == len(rows), "Incomplete predictions")
    for x in outputs:
        require(
            isinstance(x["raw"], str)
            and isinstance(x["assisted"], str)
            and isinstance(x["actions"], list),
            "Malformed prediction",
        )
        require(x["actions"] or x["raw"] == x["assisted"], "Unexplained SQL change")


def settings_for(freeze, name):
    common = {
        k: freeze[k]
        for k in (
            "base_sha256",
            "source_sha256",
            "manifest_sha256",
            "split",
            "prune",
            "sample_ids",
            "chat_template_sha256",
            "adapter_config_sha256",
        )
    }
    return {**common, "model": freeze["models"][name]}


def checkpoint(folder, name, rows, settings, *, complete=False):
    file = folder / f"{name}-checkpoint.json"
    if not file.exists():
        require(not complete, "Both models must finish before scoring")
        return []
    data = read(file)
    require(data["settings"] == settings, "Refusing a mismatched checkpoint")
    check_outputs(data["outputs"], rows, complete=complete)
    return data["outputs"]


def collect(folder, name, rows, settings):
    outputs = checkpoint(folder, name, rows, settings)
    if len(outputs) == len(rows):
        print(name, "already complete")
        return
    model = MacPredictor(ADAPTERS[name])
    require(
        model.metadata == settings["model"],
        "Model or decoding settings differ from Stage 15",
    )
    schemas = read(PROCESSED / "schemas.json")
    print(
        name,
        model.metadata["device"],
        "starting at",
        len(outputs),
        "of",
        len(rows),
        flush=True,
    )
    start = time.monotonic()
    for row in rows[len(outputs) :]:
        db = row["db_id"]
        prediction = generate(model, row["question"], schemas[db], database_path(db))
        outputs.append({"id": row["id"], **prediction})
        if len(outputs) % 10 == 0 or len(outputs) == len(rows):
            save(
                folder / f"{name}-checkpoint.json",
                {"settings": settings, "outputs": outputs},
            )
            print(
                name,
                len(outputs),
                "of",
                len(rows),
                "elapsed",
                round(time.monotonic() - start, 1),
                "seconds",
                flush=True,
            )


def score_both(folder, rows, freeze):
    inputs = {}
    for name in MODELS:
        settings = settings_for(freeze, name)
        inputs[name] = checkpoint(folder, name, rows, settings, complete=True)
    for name in MODELS:
        for mode in ("raw", "assisted"):
            result = score(rows, inputs[name], mode, settings_for(freeze, name))
            file = folder / f"{name}-{mode}.json"
            if file.exists():
                require(read(file) == result, f"Replay changed for {name}-{mode}")
            else:
                save(file, result)
            print(
                name,
                mode,
                {
                    k: result[k]
                    for k in ("count", "correct", "gold_errors", "prediction_errors")
                },
                flush=True,
            )


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--final",
        action="store_true",
        required=True,
        help="Use the reserved official dev split for the frozen comparison",
    )
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    parser.add_argument("task", choices=(*MODELS, "score"))
    args = parser.parse_args(argv)
    rows = dev_rows()
    freeze = frozen_settings(rows)
    folder = args.directory
    folder.mkdir(parents=True, exist_ok=True)
    plan = folder / "protocol.json"
    if plan.exists():
        require(read(plan) == freeze, "Frozen protocol mismatch")
    else:
        require(not any(folder.glob("*.json")), "Choose a new directory")
        save(plan, freeze)
    if args.task == "score":
        score_both(folder, rows, freeze)
    else:
        collect(folder, args.task, rows, settings_for(freeze, args.task))


if __name__ == "__main__":
    main(sys.argv[1:])
