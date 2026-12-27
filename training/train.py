"""Train a LoRA adapter for Qwen3.5-4B on Apple Metal.

Run: .venv-v1/bin/python training/train.py
Stop with Control + C. Run it again with --resume to continue from the last save.

The table description is the same in most questions and is slow to learn from, so each
step reads it quickly first and then learns only from the question and its SQL.
"""

import argparse
import json
import math
import os
import random
import re
import subprocess
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")

import mlx.core as mx
import mlx.nn as nn
import mlx.optimizers as optim
from mlx.utils import tree_flatten, tree_map, tree_unflatten
from mlx_lm import load
from mlx_lm.models.cache import make_prompt_cache
from mlx_lm.tuner.utils import linear_to_lora_layers
from prompt import JOBS_SCHEMA, encode

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models/qwen3.5-4b-mlx-4bit"
DATA = ROOT / "data/lora"
LORA = {"rank": 16, "scale": 2.0, "dropout": 0.0}
LAYERS = 16  # train the top half of the 32 layers, which fits easily in 16 GB of memory
GROUP = 4  # questions per weight update
LONGEST = 130  # skip the few longer examples, which need too much memory
LEARNING_RATE = 6e-5


def prepare(tokenizer, row):
    """Return (description tokens, question + SQL tokens, number of question tokens)."""
    schema = row.get("schema", JOBS_SCHEMA)
    prompt = encode(tokenizer, row["question"], schema)
    other = encode(tokenizer, "Zebra?", schema)
    split = next(i for i, (a, b) in enumerate(zip(prompt, other)) if a != b)
    answer = tokenizer.encode(row["sql"] + "<|im_end|>", add_special_tokens=False)
    return prompt[:split], prompt[split:] + answer, len(prompt) - split


def loss_for(model, cache, tokens, question_length):
    logits = model(tokens[None, :-1], cache=cache)[0, question_length - 1 :]
    return nn.losses.cross_entropy(logits.astype(mx.float32), tokens[question_length:], reduction="mean")


def read_description(model, tokens):
    model.eval()
    cache = make_prompt_cache(model)
    model(mx.array(tokens)[None], cache=cache)
    mx.eval([c.state for c in cache])
    return cache


def battery():
    """Return the battery level when unplugged, otherwise 100."""
    text = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True).stdout
    level = re.search(r"(\d+)%", text)
    return int(level[1]) if level and "Battery Power" in text else 100


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "models/qwen3.5-4b-jobs-lora-2")
    parser.add_argument("--limit", type=int, help="use only this many questions, for a quick trial")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.output.exists() and not args.resume:
        parser.error(f"{args.output} already exists. Use --resume or another --output.")

    mx.random.seed(7)
    model, tokenizer = load(str(MODEL))
    model.freeze()
    linear_to_lora_layers(model, LAYERS, LORA)
    rows = [json.loads(x) for x in (DATA / "train.jsonl").read_text().splitlines()]
    random.Random(7).shuffle(rows)
    train = [x for x in (prepare(tokenizer, r) for r in rows[: args.limit]) if len(x[1]) <= LONGEST]
    checks = [json.loads(x) for x in (DATA / "valid.jsonl").read_text().splitlines()]
    valid = {name: [prepare(tokenizer, r) for r in checks if ("db" in r) == other] for name, other in (("jobs", False), ("other_databases", True))}

    updates = len(train) // GROUP
    warm = max(1, updates // 20)
    schedule = optim.join_schedules(
        [optim.linear_schedule(0, LEARNING_RATE, warm), optim.cosine_decay(LEARNING_RATE, updates - warm, LEARNING_RATE / 10)], [warm]
    )
    optimizer = optim.AdamW(schedule, weight_decay=0.01)
    optimizer.init(model.trainable_parameters())
    log, start = [], 0
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "adapter_config.json").write_text(
        json.dumps({"fine_tune_type": "lora", "num_layers": LAYERS, "lora_parameters": LORA}, indent=1)
    )
    if args.resume:
        log = json.loads((args.output / "log.json").read_text())
        start = log[-1]["update"]
        model.load_weights(str(args.output / "adapters.safetensors"), strict=False)
        optimizer.state = tree_unflatten(list(mx.load(str(args.output / "optimizer.safetensors")).items()))
    size = sum(p.size for _, p in tree_flatten(model.trainable_parameters()))
    print(f"{len(train)} questions, {updates} updates, {size:,} trainable numbers", flush=True)
    step = nn.value_and_grad(model, loss_for)

    def check():
        result = {}
        for name, items in valid.items():
            losses = [loss_for(model, read_description(model, d), mx.array(t), n).item() for d, t, n in items]
            result[name] = round(sum(losses) / len(losses), 4)
        return result

    def save(update, train_loss):
        entry = {"update": update, "train_loss": round(train_loss, 4), "valid_loss": check(), "minutes": round((time.time() - began) / 60, 1)}
        log.append(entry)
        weights = dict(tree_flatten(model.trainable_parameters()))
        mx.save_safetensors(str(args.output / "adapters.safetensors"), weights)
        if update % 200 == 0:  # keep earlier versions, in case a later one overfits
            mx.save_safetensors(str(args.output / f"step-{update}.safetensors"), weights)
        mx.save_safetensors(str(args.output / "optimizer.safetensors"), dict(tree_flatten(optimizer.state)))
        (args.output / "log.json").write_text(json.dumps(log, indent=1))
        print(entry, f"peak {mx.get_peak_memory() / 1e9:.1f} GB", flush=True)

    began, recent = time.time(), []
    if not args.resume:
        print("validation loss before training", check(), flush=True)
    for update in range(start, updates):
        total = None
        for description, tokens, n in train[update * GROUP : (update + 1) * GROUP]:
            cache = read_description(model, description)
            for layer in model.layers[-LAYERS:]:
                layer.train()
            loss, gradient = step(model, cache, mx.array(tokens), n)
            total = gradient if total is None else tree_map(mx.add, total, gradient)
            mx.eval(loss, total)
            recent.append(loss.item())
            if not math.isfinite(recent[-1]):
                raise SystemExit("Training became unstable, so it was stopped.")
        gradient, _ = optim.clip_grad_norm(tree_map(lambda g: g / GROUP, total), 1.0)
        optimizer.update(model, gradient)
        mx.eval(model.trainable_parameters(), optimizer.state)
        mx.clear_cache()
        done = update + 1
        if done % 10 == 0:
            print(f"update {done}/{updates} loss {sum(recent[-40:]) / len(recent[-40:]):.4f} {(time.time() - began) / 60:.1f} min", flush=True)
        if done % 100 == 0 or done == updates:
            save(done, sum(recent[-200:]) / len(recent[-200:]))
            if battery() <= 20 and done != updates:
                raise SystemExit("Battery is low. Plug in the Mac and run again with --resume.")
    print("Training finished", flush=True)


if __name__ == "__main__":
    main()
