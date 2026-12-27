"""Score the model by running its SQL and comparing the results with the correct answers.

Run: .venv-v1/bin/python training/evaluate.py original --test final
     .venv-v1/bin/python training/evaluate.py lora2 --test final --adapter models/qwen3.5-4b-jobs-lora-2
Tests: jobs, new and final are ours. The spider tests are outside data on databases never used in training.
"""

import argparse
import itertools
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
sys.path.append(str(Path(__file__).resolve().parent.parent))

import final_questions
import new_questions
from database import open_read_only
from make_data import DATABASE, ROOT, spider_rows
from mlx_lm import load, stream_generate
from prompt import JOBS_SCHEMA, encode
from test_questions import ALSO_CORRECT, TESTS

MODEL = ROOT / "models/qwen3.5-4b-mlx-4bit"
RESULTS = ROOT / "training/results"
SPIDER_DATABASES = ROOT / "data/raw/spider/database"


def run_sql(path, sql, seconds=20, rows=5000):
    """Run one read-only query with a time limit."""
    con = open_read_only(path)
    try:
        end = time.monotonic() + seconds
        con.set_progress_handler(lambda: int(time.monotonic() > end), 10_000)
        return con.execute(sql).fetchmany(rows)
    finally:
        con.close()


def same_value(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        return math.isclose(a, b, rel_tol=1e-5, abs_tol=0.006)  # allows rounding to 2 decimals
    return a == b


def ordered(rows):
    return sorted(rows, key=lambda r: [(v is not None, isinstance(v, str), round(v, 1) if isinstance(v, float) else v if v is not None else 0) for v in r])


def same_result(correct, given):
    """True if the rows match in any order. Extra columns in the model's answer are fine."""
    if len(correct) != len(given):
        return False
    if not correct:
        return True
    need, have = len(correct[0]), len(given[0])
    if have < need:
        return False
    columns = [ordered([(r[i],) for r in given]) for i in range(have)]
    options = []
    for i in range(need):
        want = ordered([(r[i],) for r in correct])
        options.append([j for j in range(have) if all(same_value(x[0], y[0]) for x, y in zip(want, columns[j]))])
    target = ordered(correct)
    for pick in itertools.islice(itertools.product(*options), 200):
        if len(set(pick)) == need:
            chosen = ordered([tuple(r[j] for j in pick) for r in given])
            if all(same_value(x, y) for a, b in zip(target, chosen) for x, y in zip(a, b)):
                return True
    return False


def write_sql(model, tokenizer, question, schema, previous=None):
    text = ""
    for part in stream_generate(model, tokenizer, encode(tokenizer, question, schema, previous), max_tokens=400):
        text += part.text
    return re.sub(r"^```\w*\s*|\s*```$", "", text.strip()).strip()


def questions_for(test, folder):
    """Return the questions of one test."""
    def rows(level, pairs, schema, path, also):
        return [{"level": level, "question": q, "sql": s, "also": also.get(q), "schema": schema, "path": path} for q, s in pairs]

    if test == "jobs":
        return [{**t, "also": ALSO_CORRECT.get(t["question"]), "schema": JOBS_SCHEMA, "path": DATABASE} for t in TESTS]
    if test == "new":
        n, charging = new_questions, folder / "charging.sqlite"
        n.build_charging(charging)
        return (
            rows("reworded", n.REWORDED, JOBS_SCHEMA, DATABASE, n.ALSO_CORRECT)
            + rows("new_sql", n.NEW_SQL, JOBS_SCHEMA, DATABASE, n.ALSO_CORRECT)
            + rows("new_database", n.NEW_DATABASE, n.CHARGING_SCHEMA, charging, n.ALSO_CORRECT)
        )
    if test == "final":
        f = final_questions
        f.build_farms(folder / "farms.sqlite")
        f.build_podcasts(folder / "podcasts.sqlite")
        return (
            rows("jobs", f.JOBS, JOBS_SCHEMA, DATABASE, f.ALSO_CORRECT)
            + rows("farms", f.FARMS, f.FARM_SCHEMA, folder / "farms.sqlite", f.ALSO_CORRECT)
            + rows("podcasts", f.PODCASTS, f.PODCAST_SCHEMA, folder / "podcasts.sqlite", f.ALSO_CORRECT)
        )
    split, start, end = {"spider-valid": ("validation", 40, 190), "spider-first": ("dev", 0, 100), "spider-final": ("dev", 100, 400)}[test]
    return [
        {**r, "level": test, "path": SPIDER_DATABASES / r["db"] / f"{r['db']}.sqlite"}
        for r in spider_rows(split, end, 10**6)[start:]
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="results are saved as training/results/<name>-<test>.json")
    parser.add_argument("--test", required=True, choices=["jobs", "new", "final", "spider-first", "spider-valid", "spider-final"])
    parser.add_argument("--adapter")
    args = parser.parse_args()
    model, tokenizer = load(str(MODEL), adapter_path=args.adapter)
    report, scores = [], {}
    with tempfile.TemporaryDirectory() as folder:
        for q in questions_for(args.test, Path(folder)):
            sql, error = write_sql(model, tokenizer, q["question"], q["schema"]), ""
            try:
                given = run_sql(q["path"], sql)
                correct = any(same_result(run_sql(q["path"], a, 60), given) for a in (q["sql"], q.get("also")) if a)
            except (sqlite3.Error, sqlite3.Warning) as problem:
                correct, error = False, str(problem)
            scores.setdefault(q["level"], []).append(correct)
            report.append({"level": q["level"], "question": q["question"], "correct": correct, "model_sql": sql, "correct_sql": q["sql"], "error": error})
    summary = {"all": f"{sum(r['correct'] for r in report)}/{len(report)}", **{k: f"{sum(v)}/{len(v)}" for k, v in scores.items()}}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{args.name}-{args.test}.json").write_text(json.dumps({"summary": summary, "answers": report}, indent=1, ensure_ascii=False))
    print(args.name, args.test, summary)


if __name__ == "__main__":
    main()
