"""Freeze a second, reproducible validation sample and collect untouched predictions."""

import json
import random
import re

from text2sql.data import PROCESSED, RAW, ROOT, digest, verify_prepared, write_json
from text2sql.evaluate import evaluate
from text2sql.mac import MacPredictor

REPORTS = ROOT / "reports"
PILOT = ROOT / "models/mac-8bit-pilot"
FIRST = REPORTS / "mac-8bit-tuned-100.json"
SECOND = REPORTS / "mac-8bit-fresh-100.json"


def sample():
    first = json.loads(FIRST.read_text())
    run = json.loads((PILOT / "run.json").read_text())
    rows = json.loads((PROCESSED / "validation.json").read_text())
    used = set(first["sample_ids"]) | set(run["validation_ids"])

    def normalized(value):
        return re.sub(r"\s+", "", value.lower().rstrip(";"))

    excluded = {(r["db_id"], normalized(r["query"])) for r in rows if r["id"] in used}
    questions = {normalized(r["question"]) for r in rows if r["id"] in used}
    pool = [
        r
        for r in rows
        if r["id"] not in used
        and normalized(r["question"]) not in questions
        and (r["db_id"], normalized(r["query"])) not in excluded
    ]
    return random.Random(1301).sample(pool, 100)


def main():
    verify_prepared()
    if SECOND.exists():
        raise SystemExit("The second sample has already been scored.")
    rows = sample()
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    model = MacPredictor(PILOT)
    predictions = []
    for i, row in enumerate(rows, 1):
        predictions.append(model.predict(row["question"], schemas[row["db_id"]]))
        if i % 10 == 0:
            print("Generated", i, flush=True)
    report = evaluate(rows, predictions, RAW)
    report.update(
        split="validation",
        sample_ids=[r["id"] for r in rows],
        model=model.metadata,
        prune=False,
        generation_errors=[],
        manifest_sha256=digest(PROCESSED / "manifest.json"),
    )
    write_json(SECOND, report)


if __name__ == "__main__":
    main()
