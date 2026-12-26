"""Pair the six Stage 15 execution reports on the frozen internal validation set."""

import argparse
import json
import random
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from text2sql.data import PROCESSED, ROOT, digest, verify_prepared, write_json
from text2sql.mac import IDENTITY

REPORTS = ROOT / "reports"
MODELS = ("base", "pilot", "full")
MODES = ("raw", "assisted")
KEYS = [f"{model}-{mode}" for mode in MODES for model in MODELS]
PAIRS = [
    (f"{later}-{mode}", f"{earlier}-{mode}")
    for mode in MODES
    for earlier, later in combinations(MODELS, 2)
] + [(f"{m}-assisted", f"{m}-raw") for m in MODELS]
METRIC = "local_execution_agreement"
SEED, DRAWS = 1501, 5000


def read(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exploratory_ids(rows, seen):
    """Mirror Stage 13 matching. Exclude duplicates of exposed cases only."""

    def norm(s):
        return re.sub(r"\s+", "", s.lower().rstrip(";"))

    used = [r for r in rows if r["id"] in seen]
    questions = {norm(r["question"]) for r in used}
    queries = {(r["db_id"], norm(r["query"])) for r in used}
    return {
        r["id"]
        for r in rows
        if r["id"] not in seen
        and norm(r["question"]) not in questions
        and (r["db_id"], norm(r["query"])) not in queries
    }


def index_reports(reports, rows, manifest, adapters):
    """Verify every question, database, reference, inference setting and total."""
    truth = {r["id"]: (r["db_id"], r["question"], r["query"]) for r in rows}
    ids = reports["base-raw"]["sample_ids"]
    require(
        len(ids) == len(truth) == len(rows) and set(ids) == truth.keys(),
        "Incomplete or duplicate validation IDs",
    )
    reference = reports["base-raw"]
    require(
        reference["base_sha256"] and reference["source_sha256"], "Missing file hashes"
    )
    baseline = reference["model"]
    settings = {
        **IDENTITY,
        "backend": "mlx-metal",
        "quantized": True,
        "device": baseline["device"],
        "packages": baseline["packages"],
        "generation": {"do_sample": False, "max_new_tokens": 256, "max_context": 4096},
    }
    indexed = {}
    for key in KEYS:
        report = reports[key]
        model, mode = key.split("-")
        assisted = mode == "assisted"
        metadata = report["model"]
        require(
            report["metric"] == METRIC
            and report["manifest_sha256"] == manifest
            and report["split"] == "validation"
            and report["sample_ids"] == ids
            and report["base_sha256"] == reference["base_sha256"]
            and report["source_sha256"] == reference["source_sha256"]
            and report["prune"] is False
            and report["repair"] is assisted,
            f"{key}: mismatched evaluation settings or sample",
        )
        require(
            all(metadata.get(k) == v for k, v in settings.items()),
            f"{key}: inference mismatch",
        )
        require(
            metadata.get("adapter_sha256") == adapters[model]
            and bool(metadata.get("adapter")) == (model != "base"),
            f"{key}: adapter mismatch",
        )
        details = report["details"]
        require([d["id"] for d in details] == ids, f"{key}: row order mismatch")
        by_id = {d["id"]: d for d in details}
        errors = report["generation_errors"]
        require(
            errors == reports[f"{model}-raw"]["generation_errors"]
            and all(by_id[e["id"]]["status"] == "prediction_error" for e in errors),
            f"{key}: inconsistent generation failures",
        )
        for i, d in by_id.items():
            require(
                (d["db_id"], d["question"], d["gold_sql"]) == truth[i],
                f"{key}: row mismatch {i}",
            )
            require(
                type(d["correct"]) is bool
                and (
                    d["status"] == "ok"
                    or (d["status"] == "prediction_error" and not d["correct"])
                ),
                f"{key}: invalid status {i}",
            )
            if assisted:
                raw = indexed[f"{model}-raw"][i]
                require(
                    d["original_sql"] == raw["predicted_sql"]
                    and isinstance(d["actions"], list),
                    f"{key}: different first attempt {i}",
                )
        totals = score(details)
        require(
            report["gold_errors"] == 0
            and all(
                report[k] == totals[k]
                for k in ("count", "correct", "accuracy", "prediction_errors")
            ),
            f"{key}: inconsistent totals",
        )
        indexed[key] = by_id
    return indexed


def score(details):
    n = len(details)
    correct = sum(d["correct"] for d in details)
    errors = sum(d["status"] == "prediction_error" for d in details)
    return {
        "count": n,
        "correct": correct,
        "accuracy": correct / n,
        "prediction_errors": errors,
        "executable_wrong": n - correct - errors,
    }


def summarize(indexed, ids):
    scores = {key: score([items[i] for i in ids]) for key, items in indexed.items()}
    pairs = {}
    for left, right in PAIRS:
        delta = [
            indexed[left][i]["correct"] - indexed[right][i]["correct"] for i in ids
        ]
        pairs[f"{left}_vs_{right}"] = {
            "gains": delta.count(1),
            "regressions": delta.count(-1),
            "net": sum(delta),
            "delta_pp": 100 * sum(delta) / len(ids),
        }
    return {"count": len(ids), "scores": scores, "pairs": pairs}


def cohort(indexed, selected, draws=DRAWS):
    """Paired percentile bootstrap of micro-accuracy differences by database."""
    groups = defaultdict(list)
    ids = sorted(selected)
    for i in ids:
        groups[indexed["base-raw"][i]["db_id"]].append(i)
    by_db = {db: summarize(indexed, groups[db]) for db in sorted(groups)}
    result = summarize(indexed, ids)
    result.update(sample_ids=ids, databases=len(groups), by_database=by_db)
    rng = random.Random(SEED)
    clusters = list(by_db.values())
    # One shared set of draws for all models, preserving every row in each drawn DB.
    samples = [rng.choices(clusters, k=len(clusters)) for _ in range(draws)]
    counts = [sum(db["count"] for db in sample) for sample in samples]
    for key, pair in result["pairs"].items():
        deltas = sorted(
            100 * sum(db["pairs"][key]["net"] for db in sample) / n
            for sample, n in zip(samples, counts, strict=True)
        )
        pair["ci95_pp"] = [deltas[int(0.025 * draws)], deltas[-1 - int(0.025 * draws)]]
    return result


def compare(directory):
    verify_prepared()
    manifest = digest(PROCESSED / "manifest.json")
    rows = read(PROCESSED / "validation.json")
    ids = {r["id"] for r in rows}
    adapters = {"base": None}
    monitors = set()
    for model, n in (("pilot", 500), ("full", 5967)):
        path = ROOT / "models" / f"mac-8bit-{model}"
        run = read(path / "run.json")
        adapters[model] = digest(path / "adapters.safetensors")
        require(
            run["manifest_sha256"] == manifest
            and run["base"] == IDENTITY
            and run["adapter_sha256"] == adapters[model]
            and len(set(run["train_ids"])) == n
            and ids.isdisjoint(run["train_ids"]),
            f"Unexpected {model} provenance",
        )
        monitors.update(run["validation_ids"])
    sets = {"all": ids}
    for label, name in (("original100", "tuned"), ("fresh100", "fresh")):
        prior = read(REPORTS / f"mac-8bit-{name}-100.json")
        sets[label] = set(prior["sample_ids"])
        require(
            prior["manifest_sha256"] == manifest
            and prior["split"] == "validation"
            and len(sets[label]) == 100
            and sets[label] <= ids,
            f"Unexpected historical sample {label}",
        )
    require(
        len(ids) == 1030
        and len(monitors) == 16
        and monitors <= ids
        and sets["original100"].isdisjoint(sets["fresh100"]),
        "Unexpected validation samples",
    )
    seen = sets["original100"] | sets["fresh100"] | monitors
    sets["exploratory"] = exploratory_ids(rows, seen)
    paths = {key: directory / f"{key}.json" for key in KEYS}
    reports = {k: read(p) for k, p in paths.items()}
    indexed = index_reports(reports, rows, manifest, adapters)
    return {
        "metric": METRIC,
        "split": "validation",
        "manifest_sha256": manifest,
        "adapter_sha256": adapters,
        "base_sha256": reports["base-raw"]["base_sha256"],
        "source_sha256": reports["base-raw"]["source_sha256"],
        "report_sha256": {k: digest(p) for k, p in paths.items()},
        "generation_errors": {
            k: len(v["generation_errors"]) for k, v in reports.items()
        },
        "pair_direction": "Left minus right. Gains are matches only on the left.",
        "bootstrap": {
            "seed": SEED,
            "draws": DRAWS,
            "method": "Paired percentile intervals. Resample databases with replacement, then pool questions within each draw.",
        },
        "exploratory_exclusions": {
            "previous_ids": len(seen),
            "additional_matches": len(ids - seen - sets["exploratory"]),
        },
        "cohorts": {name: cohort(indexed, selected) for name, selected in sets.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=REPORTS / "stage15")
    folder = parser.parse_args().directory
    result = compare(folder)
    write_json(folder / "comparison.json", result)
    for name, group in result["cohorts"].items():
        print(
            name, group["count"], {k: s["correct"] for k, s in group["scores"].items()}
        )
