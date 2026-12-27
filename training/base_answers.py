"""Let the original model answer Spider training questions and keep the ones it gets right.

Training on its own correct answers protects what it already knows about other databases.
Run: .venv-v1/bin/python training/base_answers.py
"""

import argparse
import json
import random
import re
import sqlite3

from evaluate import MODEL, SPIDER_DATABASES, run_sql, same_result
from make_data import OUTPUT, SPIDER, plain, schema_text
from mlx_lm import batch_generate, load
from prompt import encode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=2200)
    parser.add_argument("--batch", type=int, default=12)
    args = parser.parse_args()
    schemas = json.loads((SPIDER / "schemas.json").read_text())
    rows = json.loads((SPIDER / "train.json").read_text())
    texts = {d: schema_text(schemas[d]) for d in {r["db_id"] for r in rows}}
    random.Random(21).shuffle(rows)
    chosen, seen = [], set()
    for r in rows:
        if plain(r["query"]) not in seen and len(texts[r["db_id"]]) <= 2200:
            seen.add(plain(r["query"]))
            chosen.append(r)
    chosen = sorted(chosen[: args.count], key=lambda r: len(texts[r["db_id"]]))
    model, tokenizer = load(str(MODEL))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    right = 0
    with (OUTPUT / "spider_answers.jsonl").open("w") as file:
        for start in range(0, len(chosen), args.batch):
            group = chosen[start : start + args.batch]
            prompts = [encode(tokenizer, r["question"], texts[r["db_id"]]) for r in group]
            for r, text in zip(group, batch_generate(model, tokenizer, prompts, max_tokens=160).texts):
                sql = re.sub(r"^```\w*\s*|\s*```$", "", text.strip()).strip()
                path = SPIDER_DATABASES / r["db_id"] / f"{r['db_id']}.sqlite"
                try:
                    gold = run_sql(path, r["query"], 5)
                    given = run_sql(path, sql, 5)
                    correct = bool(gold) and same_result(gold, given) and len(gold[0]) == len(given[0])
                except (sqlite3.Error, sqlite3.Warning):
                    correct = False
                right += correct
                file.write(json.dumps({"question": r["question"], "db": r["db_id"], "schema": texts[r["db_id"]], "gold": re.sub(r"\s+", " ", r["query"]).strip(), "own": re.sub(r"\s+", " ", sql), "correct": correct}, ensure_ascii=False) + "\n")
            file.flush()
            if start // args.batch % 10 == 0:
                print(f"{start + len(group)}/{len(chosen)}, {right} right", flush=True)
    print("done", len(chosen), right, flush=True)


if __name__ == "__main__":
    main()
