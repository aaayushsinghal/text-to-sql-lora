"""Measure what finding links, the second try and the output checks add on databases with several tables.

Run: .venv-v1/bin/python training/evaluate_joins.py practice
     .venv-v1/bin/python training/evaluate_joins.py final
     .venv-v1/bin/python training/evaluate_joins.py output
Add --original to use the model without the LoRA.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

import final_questions as f
import join_questions as j
import new_questions as n
import output_questions as o
from answer import answer
from database import Database, DatabaseError, Settings
from evaluate import MODEL, RESULTS, ROOT, SPIDER_DATABASES, run_sql, same_result, write_sql
from make_data import spider_rows
from mlx_lm import load
from schema import Schema


def tests(name, folder):
    if name == "spider":
        rows = spider_rows("validation", 340, 10**6)[190:]
        return [(r["db"], [(r["question"], r["sql"])], SPIDER_DATABASES / r["db"] / f"{r['db']}.sqlite") for r in rows]
    made = {
        "practice": [("farms", f.FARMS, f.build_farms), ("podcasts", f.PODCASTS, f.build_podcasts), ("charging", n.NEW_DATABASE, n.build_charging)],
        "final": [("clinic", j.CLINIC, j.build_clinic), ("buses", j.BUSES, j.build_buses)],
        "output": [("library", o.LIBRARY, o.build_library), ("garage", o.GARAGE, o.build_garage)],
    }[name]
    result = []
    for level, pairs, build in made:
        build(folder / f"{level}.sqlite")
        result.append((level, pairs, folder / f"{level}.sqlite"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=["practice", "final", "output", "spider"])
    parser.add_argument("--original", action="store_true")
    args = parser.parse_args()
    adapter = None if args.original else str(ROOT / "models/qwen3.5-4b-jobs-lora-2")
    model, tokenizer = load(str(MODEL), adapter_path=adapter)
    saved = {}

    def write(question, tables, previous=None):
        key = (question, tables, previous)
        if key not in saved:
            saved[key] = write_sql(model, tokenizer, question, tables, previous)
        return saved[key]

    report = []
    with tempfile.TemporaryDirectory() as folder:
        for level, pairs, path in tests(args.test, Path(folder)):
            with Database(Settings(path, timeout=20, max_rows=5000)) as db:
                schema = Schema(db)
                tables = schema.text()
                bare = "\n".join(x for x in tables.splitlines() if not x.startswith("Links: "))
                for question, gold in pairs:
                    correct = run_sql(path, gold)

                    def score(sql):
                        try:
                            return same_result(correct, db.query(sql)[1])
                        except DatabaseError:
                            return False

                    without, with_links = write(question, bare), write(question, tables)

                    def finish(checks):
                        try:
                            final = answer(write, db, schema, question, checks)
                            return final.sql, bool(final.first_sql), final.warning
                        except DatabaseError as problem:
                            return getattr(problem, "sql", with_links), False, str(problem)

                    retry_only = finish(False)[0]
                    sql, retried, warning = finish(True)
                    report.append({
                        "level": level, "question": question, "correct_sql": gold,
                        "no_links": score(without), "links": score(with_links), "links_and_retry": score(retry_only), "output_checks": score(sql),
                        "sql_no_links": without, "sql_links": with_links, "sql_final": sql, "retried": retried, "warning": warning,
                    })
    steps = ("no_links", "links", "links_and_retry", "output_checks")
    summary = {s: f"{sum(r[s] for r in report)}/{len(report)}" for s in steps}
    if args.test != "spider":
        for level in dict.fromkeys(r["level"] for r in report):
            summary[level] = " -> ".join(str(sum(r[s] for r in report if r["level"] == level)) for s in steps)
    summary["second tries used"] = sum(r["retried"] for r in report)
    name = f"joins-{'original' if args.original else 'lora2'}-{args.test}"
    (RESULTS / f"{name}.json").write_text(json.dumps({"summary": summary, "answers": report}, indent=1, ensure_ascii=False))
    print(name, summary)


if __name__ == "__main__":
    main()
