"""Compare inference-only fixes using cached first attempts from the same adapter."""

import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.stage13_sample import FIRST, PILOT, REPORTS, SECOND, sample
from text2sql.data import (
    PROCESSED,
    RAW,
    database_path,
    digest,
    verify_prepared,
    write_json,
)
from text2sql.evaluate import evaluate
from text2sql.mac import MacPredictor
from text2sql.repair import repair_sql, retry_invalid


def summary(before, after):
    pairs = list(zip(before["details"], after["details"], strict=True))
    return {
        "correct": after["correct"],
        "errors": after["prediction_errors"],
        "executable_wrong": after["count"]
        - after["correct"]
        - after["prediction_errors"],
        "fixed": [x["id"] for x, y in pairs if not x["correct"] and y["correct"]],
        "regressed": [x["id"] for x, y in pairs if x["correct"] and not y["correct"]],
        "actions": dict(
            Counter(a for x in after["details"] for a in x.get("actions", []))
        ),
    }


def run(source, label, rows_by_id, schemas, model, output):
    before = json.loads(source.read_text())
    rows = [rows_by_id[i] for i in before["sample_ids"]]
    if (
        before["manifest_sha256"] != digest(PROCESSED / "manifest.json")
        or before["model"]["adapter_sha256"] != model.metadata["adapter_sha256"]
        or before["split"] != "validation"
        or before["prune"]
        or before["generation_errors"]
        or any(
            before["model"][key] != model.metadata[key]
            for key in (
                "model",
                "revision",
                "bits",
                "generation",
                "device",
                "backend",
                "packages",
            )
        )
    ):
        raise ValueError("Incompatible cached predictions")
    for row, item in zip(rows, before["details"], strict=True):
        if (row["id"], row["question"], row["db_id"], row["query"]) != (
            item["id"],
            item["question"],
            item["db_id"],
            item["gold_sql"],
        ):
            raise ValueError("Input alignment failed")
    raw = [item["predicted_sql"] for item in before["details"]]
    replay = evaluate(rows, raw, RAW)
    if [r["correct"] for r in replay["details"]] != [
        r["correct"] for r in before["details"]
    ]:
        raise ValueError("Original outcomes changed on replay")
    variants = {
        "original": [(sql, []) for sql in raw],
        "identifiers": [],
        "case_and_identifiers": [],
        "with_retry": [],
    }
    for row, sql in zip(rows, raw, strict=True):
        db = row["db_id"]
        schema = schemas[db]
        path = database_path(db)
        variants["identifiers"].append(repair_sql(path, schema, sql, match_case=False))
        fixed, edits = repair_sql(path, schema, sql)
        variants["case_and_identifiers"].append((fixed, edits))
        final, more = retry_invalid(model, path, schema, row["question"], fixed)
        variants["with_retry"].append((final, edits + more))

    summaries = {}
    for name, outputs in variants.items():
        result = evaluate(rows, [sql for sql, _ in outputs], RAW)
        for item, (_, actions), sql in zip(
            result["details"], outputs, raw, strict=True
        ):
            item.update(actions=actions, original_sql=sql)
        summaries[name] = summary(before, result)
        result.update(
            model=model.metadata,
            split="validation",
            sample_ids=before["sample_ids"],
            manifest_sha256=before["manifest_sha256"],
            prune=False,
            variant=name,
            source_sha256=digest(source),
            comparison=summaries[name],
        )
        write_json(output / f"stage13-{label}-{name}.json", result)
    print(label, summaries, flush=True)
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=REPORTS / "stage13-replay")
    output = parser.parse_args().output_dir
    output.mkdir(parents=True, exist_ok=False)
    verify_prepared()
    if json.loads(SECOND.read_text())["sample_ids"] != [r["id"] for r in sample()]:
        raise ValueError("Second sample changed")
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    validation = {
        r["id"]: r for r in json.loads((PROCESSED / "validation.json").read_text())
    }
    predictor = MacPredictor(PILOT)
    scores = {
        label: run(src, label, validation, schemas, predictor, output)
        for label, src in [("original100", FIRST), ("fresh100", SECOND)]
    }
    write_json(output / "stage13-comparison.json", scores)
