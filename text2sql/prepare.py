"""Write derived files only; raw Spider/dev/test and practice files are never changed."""

import json

from .data import (
    PROCESSED,
    RAW,
    database_path,
    digest,
    load_records,
    split_by_database,
    write_json,
)
from .schema import extract_schema


def prepare(raw=RAW, out=PROCESSED):
    train = load_records(raw / "train_spider.json")
    dev = load_records(raw / "dev.json")
    fit, val = split_by_database(train)
    sets = [{r["db_id"] for r in x} for x in (fit, val, dev)]
    if sets[0] & sets[1] or (sets[0] | sets[1]) & sets[2]:
        raise ValueError("Database leakage between train/validation/dev")
    metadata = {r["db_id"]: r for r in json.loads((raw / "tables.json").read_text())}
    schemas = {}
    db_hashes = {}
    for db in sorted(set.union(*sets)):
        path = database_path(db, raw)
        schema = extract_schema(path)
        if db not in metadata:
            raise ValueError(f"No tables.json entry for {db}")
        expected = {
            x.lower()
            for x in metadata[db]["table_names_original"]
            if not x.lower().startswith("sqlite_")
        }
        if expected != {x.lower() for x in schema}:
            raise ValueError(f"Metadata/database table mismatch: {db}")
        schemas[db] = schema
        db_hashes[db] = digest(path)
    for name, rows in [("train", fit), ("validation", val), ("dev", dev)]:
        write_json(out / f"{name}.json", rows)
    write_json(out / "schemas.json", schemas)
    manifest = {
        "seed": 42,
        "validation_database_fraction": 0.15,
        "counts": {
            k: len(v)
            for k, v in [
                ("source_train", train),
                ("train", fit),
                ("validation", val),
                ("official_dev", dev),
            ]
        },
        "databases": {
            k: sorted(v) for k, v in zip(("train", "validation", "official_dev"), sets)
        },
        "raw_sha256": {
            n: digest(raw / n) for n in ("train_spider.json", "dev.json", "tables.json")
        },
        "database_sha256": db_hashes,
        "processed_sha256": {
            n: digest(out / n)
            for n in ("train.json", "validation.json", "dev.json", "schemas.json")
        },
        "excluded": "train_others.json, test.json and test_database are not used",
        "official_dev_policy": "Final comparison only; never checkpoint selection or prompt tuning",
    }
    write_json(out / "manifest.json", manifest)
    return manifest
