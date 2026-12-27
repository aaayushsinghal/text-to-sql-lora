"""Dataset loading, path confinement, and reproducible database-disjoint splits."""

import hashlib
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/spider"
PROCESSED = ROOT / "data/processed"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_records(path):
    rows = json.loads(Path(path).read_text())
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"Empty or invalid dataset: {path}")
    for r in rows:
        if not all(
            isinstance(r.get(k), str) and r[k].strip()
            for k in ("db_id", "question", "query")
        ):
            raise ValueError("Each record needs db_id, question and query")
    return [
        {"id": i, "db_id": r["db_id"], "question": r["question"], "query": r["query"]}
        for i, r in enumerate(rows)
    ]


def database_path(db_id, raw=RAW):
    if not re.fullmatch(r"[A-Za-z0-9_]+", db_id):
        raise ValueError("Invalid database ID")
    root = (Path(raw) / "database").resolve()
    path = (root / db_id / f"{db_id}.sqlite").resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise FileNotFoundError(f"Database missing or outside dataset: {db_id}")
    return path


def sqlite_file(path):
    """Accept a SQLite database chosen by the user."""
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No such file: {path}")
    with path.open("rb") as file:
        if file.read(16) != b"SQLite format 3\0":
            raise ValueError("This is not a SQLite database file")
    return path


def split_by_database(rows, seed=42, fraction=0.15):
    if not 0 < fraction < 1:
        raise ValueError("fraction must be between 0 and 1")
    ids = sorted({r["db_id"] for r in rows})
    if len(ids) < 2:
        raise ValueError("At least two databases required")
    random.Random(seed).shuffle(ids)
    held = set(ids[: max(1, min(len(ids) - 1, round(len(ids) * fraction)))])
    return (
        [r for r in rows if r["db_id"] not in held],
        [r for r in rows if r["db_id"] in held],
    )


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def verify_prepared(raw=RAW, processed=PROCESSED):
    """Reject edited/stale derived records instead of comparing different snapshots."""
    manifest = json.loads((processed / "manifest.json").read_text())
    for root, key in ((raw, "raw_sha256"), (processed, "processed_sha256")):
        for name, expected in manifest[key].items():
            if digest(root / name) != expected:
                raise ValueError(
                    f"Dataset changed: {name}; rerun prepare and use fresh reports"
                )
    for db, expected in manifest["database_sha256"].items():
        if digest(database_path(db, raw)) != expected:
            raise ValueError(
                f"Database changed: {db}; rerun prepare and use fresh reports"
            )
    return manifest
