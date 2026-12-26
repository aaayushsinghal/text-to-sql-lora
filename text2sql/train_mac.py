"""Train a local 8-bit Qwen LoRA adapter with Apple MLX."""

import argparse
import json
import math
import random
import time
from pathlib import Path

from .data import PROCESSED, ROOT, database_path, digest, verify_prepared, write_json
from .executor import SQLRejected, check_sql
from .mac import BASE, IDENTITY, ensure_base, require_gpu
from .prompts import training_example

CONFIG = {
    "fine_tune_type": "lora",
    "num_layers": 8,
    "lora_parameters": {
        "rank": 8,
        "scale": 16.0,
        "dropout": 0.0,
        "keys": ["self_attn.q_proj", "self_attn.v_proj"],
    },
}


def invalid_targets(rows):
    """Use query plans so a large, valid result is never dropped due to row limits."""
    excluded = {}
    for row in rows:
        try:
            check_sql(database_path(row["db_id"]), row["query"])
        except SQLRejected as exc:
            excluded[row["id"]] = str(exc)
    return excluded


def examples(tokenizer, split, count, max_length, schemas, *, exclude=()):
    rows = json.loads((PROCESSED / f"{split}.json").read_text())
    random.Random(42).shuffle(rows)
    selected = []
    skipped = []
    for row in rows:
        if row["id"] in exclude:
            continue
        example = training_example(tokenizer, row, schemas[row["db_id"]], max_length)
        if example is None:
            skipped.append(row["id"])
            continue
        offset = example["labels"].count(-100)
        selected.append((row["id"], example["input_ids"], offset))
        if count and len(selected) == count:
            break
    if not selected or (count and len(selected) != count):
        raise ValueError(f"Only {len(selected)} eligible examples in {split}.")
    return selected, skipped


def sql_loss(model, tokens, offset):
    """Project only the hidden states that predict SQL and its chat terminator."""
    from mlx import nn

    hidden = model.model(tokens[:, :-1])
    logits = model.model.embed_tokens.as_linear(hidden[:, offset - 1 :])
    return nn.losses.cross_entropy(logits, tokens[:, offset:], reduction="mean")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--examples", type=int, default=500, help="0 uses every eligible fitting row"
    )
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--output", type=Path, default=ROOT / "models/mac-8bit-pilot")
    parser.add_argument(
        "--check-targets",
        action="store_true",
        help="Skip training SQL that fails the read-only SQLite planner",
    )
    parser.add_argument(
        "--expect-count",
        type=int,
        help="Abort before training if the selected count differs",
    )
    parser.add_argument(
        "--monitor-max-length",
        type=int,
        help="Keep the same validation selection as a previous run",
    )
    args = parser.parse_args()
    if args.examples < 0 or args.max_length < 1:
        parser.error("Invalid example count or token limit")
    if args.output.exists():
        parser.error("Choose a new output path to preserve your previous run")
    verify_prepared()
    gpu = require_gpu()
    ensure_base()
    import mlx.core as mx
    import mlx.optimizers as optim
    from mlx import nn
    from mlx.utils import tree_flatten, tree_map
    from mlx_lm import load
    from mlx_lm.tuner.utils import linear_to_lora_layers

    mx.random.seed(42)
    model, tokenizer = load(str(BASE))
    if not model.args.tie_word_embeddings:
        raise ValueError("This loss requires Qwen's tied token embeddings")
    model.freeze()
    linear_to_lora_layers(model, CONFIG["num_layers"], CONFIG["lora_parameters"])
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    excluded = {}
    if args.check_targets:
        excluded = invalid_targets(json.loads((PROCESSED / "train.json").read_text()))
        print("Excluded training targets", excluded, flush=True)
    train, skipped = examples(
        tokenizer, "train", args.examples, args.max_length, schemas, exclude=excluded
    )
    if len({r[0] for r in train}) != len(train) or (
        args.expect_count is not None and len(train) != args.expect_count
    ):
        raise ValueError(f"Unexpected training selection: {len(train)} rows")
    monitor_limit = args.monitor_max_length or args.max_length
    valid, _ = examples(tokenizer, "validation", 16, monitor_limit, schemas)
    params = dict(tree_flatten(model.trainable_parameters()))
    if not params or any("lora_" not in k for k in params):
        raise ValueError("Expected only LoRA weights to be trainable")
    optimizer = optim.AdamW(learning_rate=5e-5)
    gradient = nn.value_and_grad(model, sql_loss)
    out = args.output
    out.mkdir(parents=True)
    write_json(out / "adapter_config.json", CONFIG)
    run = {
        "base": IDENTITY,
        "gpu": gpu,
        "backend": "mlx-metal",
        "seed": 42,
        "train_ids": [x[0] for x in train],
        "validation_ids": [x[0] for x in valid],
        "skipped_long_ids_before_cutoff": skipped,
        "max_length": args.max_length,
        "max_observed_length": max(len(ids) for _, ids, _ in train),
        "monitor_max_length": monitor_limit,
        "excluded_invalid_targets": excluded,
        "epochs": 1,
        "trainable_parameters": sum(p.size for p in params.values()),
        "optimizer": "AdamW",
        "learning_rate": 5e-5,
        "batch_size": 4,
        "manifest_sha256": digest(PROCESSED / "manifest.json"),
        "history": [],
    }
    print(
        gpu,
        mx.default_device(),
        len(train),
        "examples,",
        run["trainable_parameters"],
        "trainable parameters",
    )
    write_json(out / "selection.json", run)
    start = time.monotonic()

    def validation_loss():
        model.eval()
        losses = [
            sql_loss(model, mx.array([ids]), offset).item() for _, ids, offset in valid
        ]
        model.train()
        return sum(losses) / len(losses)

    run["initial_validation_loss"] = validation_loss()
    if not math.isfinite(run["initial_validation_loss"]):
        raise FloatingPointError("Non-finite initial validation loss")
    print("Initial validation loss", run["initial_validation_loss"])
    losses = []
    for start_index in range(0, len(train), 4):
        batch = train[start_index : start_index + 4]
        accumulated = None
        for _, ids, offset in batch:
            loss, grads = gradient(model, mx.array([ids]), offset)
            accumulated = (
                grads
                if accumulated is None
                else tree_map(lambda x, y: x + y, accumulated, grads)
            )
            mx.eval(loss, accumulated)
            losses.append(loss.item())
            if not math.isfinite(losses[-1]):
                raise FloatingPointError("Non-finite training loss")
        batch_count = len(batch)
        optimizer.update(model, tree_map(lambda g, n=batch_count: g / n, accumulated))
        mx.eval(model.trainable_parameters(), optimizer.state)
        done = start_index + len(batch)
        if done % 20 == 0 or done == len(train):
            summary = {
                "examples": done,
                "train_loss": sum(losses) / len(losses),
                "seconds": round(time.monotonic() - start, 2),
                "peak_gb": round(mx.get_peak_memory() / 1e9, 3),
            }
            print(summary, flush=True)
            run["history"].append(summary)
            losses.clear()
        if done % 100 == 0 or done == len(train):
            weights = dict(tree_flatten(model.trainable_parameters()))
            temp = out / "pending.safetensors"
            mx.save_safetensors(str(temp), weights)
            temp.replace(out / f"step-{done}.safetensors")
            run["updates"] = int(optimizer.step.item())
            # Keep the latest optimizer state in sync with its numbered weights.
            mx.save_safetensors(
                str(temp),
                dict(tree_flatten(optimizer.state)),
                metadata={"examples": str(done), "updates": str(run["updates"])},
            )
            temp.replace(out / "optimizer.safetensors")
            write_json(out / "progress.tmp", run)
            (out / "progress.tmp").replace(out / "progress.json")

    run["final_validation_loss"] = validation_loss()
    if not math.isfinite(run["final_validation_loss"]):
        raise FloatingPointError("Non-finite validation loss")
    weights = dict(tree_flatten(model.trainable_parameters()))
    if run["updates"] != math.ceil(len(train) / 4):
        raise RuntimeError("Unexpected number of optimizer updates")
    if not all(mx.all(mx.isfinite(v)).item() for v in weights.values()):
        raise FloatingPointError("Non-finite adapter weights")
    if not any(
        mx.any(v != 0).item() for k, v in weights.items() if k.endswith("lora_b")
    ):
        raise RuntimeError("No LoRA updates detected")
    last = out / f"step-{len(train)}.safetensors"
    last.rename(out / "adapters.safetensors")
    run["adapter_sha256"] = digest(out / "adapters.safetensors")
    run["seconds"] = round(time.monotonic() - start, 2)
    write_json(out / "run.json", run)
    print("Saved", out, "final validation loss", run["final_validation_loss"])


if __name__ == "__main__":
    main()
