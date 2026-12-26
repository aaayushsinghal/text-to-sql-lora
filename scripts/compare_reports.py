"""Refuse misleading comparisons between different samples or inference settings."""

import argparse
import json
from pathlib import Path


def compare(base, adapter):
    def variant(report):
        return report.get(
            "variant", "with_retry" if report.get("repair") else "original"
        )

    if variant(base) != variant(adapter):
        raise ValueError("Comparison mismatch: repair settings")
    for field in ("metric", "split", "sample_ids", "manifest_sha256", "prune"):
        if base.get(field) != adapter.get(field):
            raise ValueError(f"Comparison mismatch: {field}")
    for field in (
        "model",
        "revision",
        "device",
        "quantized",
        "backend",
        "bits",
        "group_size",
        "generation",
        "packages",
    ):
        if base["model"].get(field) != adapter["model"].get(field):
            raise ValueError(f"Inference mismatch: {field}")
    if base["model"].get("adapter") or not adapter["model"].get("adapter"):
        raise ValueError("Expected a base report first and an adapter report second")
    return {
        name: {
            k: r[k]
            for k in (
                "count",
                "correct",
                "accuracy",
                "gold_errors",
                "prediction_errors",
            )
        }
        for name, r in [("base", base), ("adapter", adapter)]
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("baseline")
    p.add_argument("adapter")
    a = p.parse_args()
    print(
        json.dumps(
            compare(
                json.loads(Path(a.baseline).read_text()),
                json.loads(Path(a.adapter).read_text()),
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
