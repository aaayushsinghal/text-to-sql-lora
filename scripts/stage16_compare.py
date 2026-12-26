"""Compare frozen pilot and full predictions on Spider dev by local execution."""

import argparse
import random
from collections import defaultdict
from pathlib import Path

from scripts.stage15_compare import (
    DRAWS,
    METRIC,
    MODES,
    REPORTS,
    SEED,
    read,
    require,
    score,
)
from scripts.stage15_run import ADAPTERS, save, validation
from text2sql.data import PROCESSED, digest
from text2sql.mac import IDENTITY

MODELS = ("pilot", "full")
KEYS = [f"{m}-{mode}" for mode in MODES for m in MODELS]
PAIRS = [(f"full-{mode}", f"pilot-{mode}") for mode in MODES] + [
    (f"{m}-assisted", f"{m}-raw") for m in MODELS
]
DEFAULT = REPORTS / "stage16"


def dev_rows():
    # Stage 15 verifies the prepared data, both adapter checksums and training IDs.
    held = validation()
    train = read(PROCESSED / "train.json")
    rows = read(PROCESSED / "dev.json")
    # Dev IDs are local to dev.json. Only database identities cross file boundaries.
    dbs = {r["db_id"] for r in rows}
    require(
        len(rows) == 1034
        and len(dbs) == 20
        and dbs.isdisjoint(r["db_id"] for r in train + held),
        "Unexpected dev split or database overlap",
    )
    return rows


def metrics(details):
    result = score(details)
    result["gold_errors"] = sum(d["status"] == "gold_error" for d in details)
    result["executable_wrong"] -= result["gold_errors"]
    return result


def index_reports(reports, rows, manifest, adapters):
    """Reject drift, including a changed reference failure set or first attempt."""
    ids = [row["id"] for row in rows]
    require(len(ids) == len(set(ids)) and ids, "Duplicate or empty dev IDs")
    anchor = reports["pilot-raw"]
    require(anchor["source_sha256"] and anchor["base_sha256"], "Missing file hashes")
    settings = {
        **IDENTITY,
        "backend": "mlx-metal",
        "quantized": True,
        "device": anchor["model"]["device"],
        "packages": anchor["model"]["packages"],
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
            and report["split"] == "dev"
            and report["prune"] is False
            and report["repair"] is assisted
            and report["manifest_sha256"] == manifest
            and report["sample_ids"] == ids
            and report["source_sha256"] == anchor["source_sha256"]
            and report["base_sha256"] == anchor["base_sha256"],
            f"{key}: mismatched settings or sample",
        )
        require(
            all(metadata.get(k) == v for k, v in settings.items()),
            f"{key}: inference mismatch",
        )
        require(
            metadata["adapter_sha256"] == adapters[model]
            and Path(metadata["adapter"]).name == ADAPTERS[model].name,
            f"{key}: adapter mismatch",
        )
        details = report["details"]
        require([d["id"] for d in details] == ids, f"{key}: row order mismatch")
        for row, d, ref in zip(rows, details, anchor["details"], strict=True):
            i = d["id"]
            require(
                (d["db_id"], d["question"], d["gold_sql"])
                == (row["db_id"], row["question"], row["query"]),
                f"{key}: row mismatch {i}",
            )
            require(
                type(d["correct"]) is bool
                and isinstance(d["predicted_sql"], str)
                and (
                    d["status"] == "ok"
                    or (
                        d["status"] in {"prediction_error", "gold_error"}
                        and not d["correct"]
                        and d.get("error")
                    )
                ),
                f"{key}: invalid outcome {i}",
            )
            require(
                (d["status"] == "gold_error") == (ref["status"] == "gold_error"),
                f"{key}: inconsistent reference failure {i}. Replay before comparison.",
            )
            if assisted:
                raw = indexed[f"{model}-raw"][i]
                require(
                    d["original_sql"] == raw["predicted_sql"]
                    and isinstance(d["actions"], list)
                    and (d["actions"] or d["predicted_sql"] == d["original_sql"]),
                    f"{key}: inconsistent first attempt {i}",
                )
        indexed[key] = {d["id"]: d for d in details}
        errors = report["generation_errors"]
        require(
            errors == reports[f"{model}-raw"]["generation_errors"]
            and len(errors) == len({e["id"] for e in errors})
            and all(
                e["id"] in indexed[key] and indexed[key][e["id"]]["status"] != "ok"
                for e in errors
            ),
            f"{key}: inconsistent generation errors",
        )
        totals = metrics(details)
        require(
            all(report[k] == v for k, v in totals.items() if k != "executable_wrong"),
            f"{key}: inconsistent totals",
        )
    return indexed


def summarize(indexed, ids):
    scores = {key: metrics([items[i] for i in ids]) for key, items in indexed.items()}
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


def cohort(indexed, ids, draws=DRAWS):
    """Use the same paired whole-database bootstrap as Stage 15."""
    groups = defaultdict(list)
    for i in ids:
        groups[indexed["pilot-raw"][i]["db_id"]].append(i)
    by_db = {db: summarize(indexed, groups[db]) for db in sorted(groups)}
    result = summarize(indexed, ids)
    result.update(sample_ids=ids, databases=len(groups), by_database=by_db)
    rng = random.Random(SEED)
    clusters = list(by_db.values())
    samples = [rng.choices(clusters, k=len(clusters)) for _ in range(draws)]
    counts = [sum(db["count"] for db in sample) for sample in samples]
    for key, pair in result["pairs"].items():
        deltas = sorted(
            100 * sum(db["pairs"][key]["net"] for db in sample) / n
            for sample, n in zip(samples, counts, strict=True)
        )
        tail = int(0.025 * draws)
        pair["ci95_pp"] = [deltas[tail], deltas[-1 - tail]]
    return result


def analyze(indexed, draws=DRAWS):
    primary = indexed["pilot-raw"]
    errors = [
        {k: d[k] for k in ("id", "db_id", "error")}
        for d in primary.values()
        if d["status"] == "gold_error"
    ]
    groups = {"all": cohort(indexed, list(primary), draws)}
    if errors and len(errors) < len(primary):
        groups["scorable"] = cohort(
            indexed,
            [i for i, d in primary.items() if d["status"] != "gold_error"],
            draws,
        )
    return {"reference_errors": errors, "cohorts": groups}


def compare(directory):
    rows = dev_rows()
    adapters = {m: digest(ADAPTERS[m] / "adapters.safetensors") for m in MODELS}
    manifest = digest(PROCESSED / "manifest.json")
    paths = {key: directory / f"{key}.json" for key in KEYS}
    reports = {k: read(p) for k, p in paths.items()}
    indexed = index_reports(reports, rows, manifest, adapters)
    return {
        "metric": METRIC,
        "split": "dev",
        "manifest_sha256": manifest,
        "adapter_sha256": adapters,
        "base_sha256": reports["pilot-raw"]["base_sha256"],
        "source_sha256": reports["pilot-raw"]["source_sha256"],
        "report_sha256": {k: digest(p) for k, p in paths.items()},
        "generation_errors": {
            k: len(v["generation_errors"]) for k, v in reports.items()
        },
        "pair_direction": "Left minus right. Gains are matches only on the left.",
        "reference_policy": "All dev questions count in the primary score. Reference errors count as misses for both models. The optional secondary score excludes only those references.",
        "bootstrap": {
            "seed": SEED,
            "draws": DRAWS,
            "method": "Paired percentile intervals. Resample whole databases with replacement and pool questions in each draw.",
        },
        **analyze(indexed),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    folder = parser.parse_args().directory
    result = compare(folder)
    save(folder / "comparison.json", result)
    for name, group in result["cohorts"].items():
        print(
            name, group["count"], {k: s["correct"] for k, s in group["scores"].items()}
        )
    print("Reference errors", result["reference_errors"])
