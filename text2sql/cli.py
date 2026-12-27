import argparse
import json
import random
from pathlib import Path

from .data import PROCESSED, RAW, ROOT, database_path, digest, write_json


def main():
    p = argparse.ArgumentParser(description="Text-to-SQL project")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare")
    audit = sub.add_parser("audit")
    audit.add_argument(
        "--split", choices=["train", "validation", "dev"], default="validation"
    )
    infer = sub.add_parser("infer")
    infer.add_argument(
        "--db", required=True, help="Spider database name or path to a SQLite file"
    )
    infer.add_argument("--question", required=True)
    infer.add_argument("--adapter")
    infer.add_argument("--prune", action="store_true")
    infer.add_argument("--quantize", action="store_true")
    ev = sub.add_parser("evaluate")
    ev.add_argument("--split", choices=["validation", "dev"], default="validation")
    ev.add_argument("--limit", type=int, default=100)
    ev.add_argument("--adapter")
    ev.add_argument("--prune", action="store_true")
    ev.add_argument("--quantize", action="store_true")
    ev.add_argument("--output", required=True)
    ev.add_argument("--final", action="store_true")
    ui = sub.add_parser("ui")
    ui.add_argument("--adapter")
    ui.add_argument("--port", type=int, default=7860)
    for command in (infer, ev, ui):
        command.add_argument(
            "--mac", action="store_true", help="Use local Apple GPU with 8-bit MLX"
        )
    for command in (infer, ev):
        command.add_argument(
            "--repair",
            action="store_true",
            help="Use schema and value checks and one retry on unresolved names",
        )
    args = p.parse_args()
    if args.command == "prepare":
        from .prepare import prepare

        print(json.dumps(prepare()["counts"], indent=2))
        return
    if args.command == "ui":
        from .ui import launch

        launch(args.adapter, args.port, args.mac)
        return
    from .data import sqlite_file, verify_prepared

    own_file = args.command == "infer" and Path(args.db).expanduser().is_file()
    if not own_file:
        verify_prepared()
    if args.command == "audit":
        from .evaluate import evaluate

        rows = json.loads((PROCESSED / f"{args.split}.json").read_text())
        report = evaluate(rows, [r["query"] for r in rows], RAW, timeout=0.5)
        report["purpose"] = "Reference-query plumbing audit, not model performance"
        write_json(ROOT / f"reports/gold-audit-{args.split}.json", report)
        print({k: v for k, v in report.items() if k != "details"})
        return
    from .inference import load_predictor
    from .repair import improve_prediction
    from .schema import extract_schema

    if args.command == "infer":
        path = sqlite_file(args.db) if own_file else database_path(args.db)
        model = load_predictor(args.adapter, args.quantize, args.mac)
        schema = extract_schema(path)
        sql = model.predict(args.question, schema, args.prune)
        if args.repair:
            sql, _ = improve_prediction(model, path, schema, args.question, sql)
        print(sql)
        from .executor import execute_sql

        print(execute_sql(path, sql))
        return
    if args.split == "dev" and not args.final:
        p.error(
            "Official dev is reserved: use --final only after fixing all choices on internal validation"
        )
    if args.limit < 0:
        p.error("--limit must be zero (all) or positive")
    out = Path(args.output)
    if out.exists():
        p.error("Report exists; choose a new output filename")
    rows = json.loads((PROCESSED / f"{args.split}.json").read_text())
    # Fixed random sample; identical record IDs for baseline and adapter, without grouping bias.
    random.Random(42).shuffle(rows)
    if args.limit:
        rows = rows[: args.limit]
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    model = load_predictor(args.adapter, args.quantize, args.mac)
    predictions = []
    generation_errors = []
    diagnostics = []
    for i, r in enumerate(rows):
        raw, edits = "", []
        try:
            schema = schemas[r["db_id"]]
            raw = model.predict(r["question"], schema, args.prune)
            sql = raw
            if args.repair:
                sql, edits = improve_prediction(
                    model, database_path(r["db_id"]), schema, r["question"], raw
                )
            predictions.append(sql)
        except (ValueError, RuntimeError) as e:
            predictions.append("")
            generation_errors.append({"id": r["id"], "error": str(e)})
        diagnostics.append((raw, edits))
        print(f"Generated {i + 1}/{len(rows)}", flush=True)
    from .evaluate import evaluate

    report = evaluate(rows, predictions, RAW)
    if args.repair:
        for item, (raw, edits) in zip(report["details"], diagnostics, strict=True):
            item.update(original_sql=raw, actions=edits)
    report.update(
        repair=args.repair,
        model=model.metadata,
        split=args.split,
        prune=args.prune,
        generation_errors=generation_errors,
        manifest_sha256=digest(PROCESSED / "manifest.json"),
        sample_ids=[r["id"] for r in rows],
    )
    write_json(out, report)
    print({k: v for k, v in report.items() if k not in ("details", "sample_ids")})


if __name__ == "__main__":
    main()
