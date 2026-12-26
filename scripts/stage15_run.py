"""Score three MLX configurations on internal validation with paired raw and repaired SQL."""

import argparse
import hashlib
import json
import random
import time
from pathlib import Path

from text2sql.data import (
    PROCESSED,
    RAW,
    ROOT,
    database_path,
    digest,
    verify_prepared,
    write_json,
)
from text2sql.evaluate import evaluate
from text2sql.mac import BASE, IDENTITY, MacPredictor
from text2sql.repair import improve_prediction

ADAPTERS = {
    "base": None,
    "pilot": ROOT / "models/mac-8bit-pilot",
    "full": ROOT / "models/mac-8bit-full",
}
DEFAULT = ROOT / "reports/stage15"


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    temp = path.with_suffix(".tmp")
    write_json(temp, data)
    temp.replace(path)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def validation():
    verify_prepared()
    rows = read(PROCESSED / "validation.json")
    train = read(PROCESSED / "train.json")
    ids = {r["id"] for r in rows}
    if (
        len(rows) != len(ids)
        or len(ids) != 1030
        or {r["db_id"] for r in train} & {r["db_id"] for r in rows}
    ):
        raise ValueError("Unexpected validation split")
    manifest = digest(PROCESSED / "manifest.json")
    for name, size in (("pilot", 500), ("full", 5967)):
        run = read(ADAPTERS[name] / "run.json")
        if (
            run["manifest_sha256"] != manifest
            or run["base"] != IDENTITY
            or len(set(run["train_ids"])) != size
            or not set(run["train_ids"]) <= {r["id"] for r in train}
            or run["adapter_sha256"] != digest(ADAPTERS[name] / "adapters.safetensors")
        ):
            raise ValueError(f"Incompatible {name} run")
    random.Random(42).shuffle(rows)
    return rows


def generate(model, question, schema, path):
    try:
        raw = model.predict(question, schema, False)
    except ValueError as e:
        return dict(raw="", assisted="", actions=[], error=str(e))
    assisted, actions = improve_prediction(model, path, schema, question, raw)
    return dict(raw=raw, assisted=assisted, actions=actions)


def score(rows, outputs, variant, settings):
    report = evaluate(rows, [o[variant] for o in outputs], RAW)
    report.update(
        **settings,
        repair=(variant == "assisted"),
        generation_errors=[
            {"id": o["id"], "error": o["error"]} for o in outputs if "error" in o
        ],
    )
    for item, output in zip(report["details"], outputs, strict=True):
        if item["id"] != output["id"]:
            raise ValueError("Prediction alignment changed")
        if variant == "assisted":
            item.update(original_sql=output["raw"], actions=output["actions"])
    return report


def run(name, out):
    rows = validation()
    schemas = read(PROCESSED / "schemas.json")
    model = MacPredictor(ADAPTERS[name])
    settings = dict(
        model=model.metadata,
        split="validation",
        prune=False,
        manifest_sha256=digest(PROCESSED / "manifest.json"),
        sample_ids=[r["id"] for r in rows],
        source_sha256={
            p.name: sha(p)
            for p in [
                Path(__file__),
                *[
                    ROOT / "text2sql" / f"{m}.py"
                    for m in (
                        "mac",
                        "inference",
                        "prompts",
                        "schema",
                        "repair",
                        "executor",
                        "evaluate",
                    )
                ],
            ]
        },
        base_sha256={
            p.name: sha(p)
            for p in BASE.iterdir()
            if p.is_file() and p.suffix in (".json", ".safetensors", ".txt")
        },
    )
    checkpoint = out / f"{name}-checkpoint.json"
    outputs = []
    if checkpoint.exists():
        state = read(checkpoint)
        if (
            state["settings"] != settings
            or [x["id"] for x in state["outputs"]]
            != settings["sample_ids"][: len(state["outputs"])]
        ):
            raise ValueError("Checkpoint mismatch. Pick a new output directory.")
        outputs = state["outputs"]
    started = time.monotonic()
    print(
        name,
        "starting at",
        len(outputs),
        "of",
        len(rows),
        model.metadata["device"],
        flush=True,
    )
    for row in rows[len(outputs) :]:
        db = row["db_id"]
        prediction = generate(model, row["question"], schemas[db], database_path(db))
        outputs.append(dict(id=row["id"], **prediction))
        if len(outputs) % 10 == 0 or len(outputs) == len(rows):
            save(checkpoint, dict(settings=settings, outputs=outputs))
            print(
                name,
                len(outputs),
                "of",
                len(rows),
                "elapsed",
                round(time.monotonic() - started, 1),
                "seconds",
                flush=True,
            )
    for variant in ("raw", "assisted"):
        path = out / f"{name}-{variant}.json"
        report = score(rows, outputs, variant, settings)
        if path.exists() and read(path) != report:
            raise ValueError(f"Existing scores differ on replay: {path}")
        if not path.exists():
            save(path, report)
        print(
            name,
            variant,
            {
                k: report[k]
                for k in ("count", "correct", "gold_errors", "prediction_errors")
            },
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=ADAPTERS)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    run(args.name, args.out)
