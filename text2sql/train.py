"""NVIDIA QLoRA training, with assistant-only labels and explicit length exclusions."""

import argparse
import json
from pathlib import Path

from . import MODEL_ID, MODEL_REVISION
from .data import PROCESSED, digest, write_json
from .prompts import training_example


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="models/qwen-sql-adapter")
    p.add_argument("--epochs", type=float, default=1)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--max-length", type=int, default=2048)
    p.add_argument("--prune", action="store_true")
    p.add_argument("--revision", default=MODEL_REVISION)
    a = p.parse_args()
    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        Trainer,
        TrainingArguments,
        set_seed,
    )

    if not torch.cuda.is_available():
        raise SystemExit("GPU training boundary: choose a Colab NVIDIA GPU runtime.")
    from .data import verify_prepared

    verify_prepared()
    out = Path(a.output)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(
            "Choose a new empty output directory; existing adapters are never overwritten."
        )
    set_seed(42)
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_ID, revision=a.revision, trust_remote_code=False
    )
    tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    counts = {}
    datasets = {}
    for split in ("train", "validation"):
        rows = json.loads((PROCESSED / f"{split}.json").read_text())
        encoded = [
            training_example(tokenizer, r, schemas[r["db_id"]], a.max_length, a.prune)
            for r in rows
        ]
        good = [e for e in encoded if e is not None]
        counts[split] = {
            "source": len(rows),
            "kept": len(good),
            "dropped_too_long": len(rows) - len(good),
        }
        if not good:
            raise ValueError("No examples fit; increase max-length")
        datasets[split] = Dataset.from_list(good)
        if a.max_steps > 0:
            datasets[split] = datasets[split].select(
                range(min(len(good), 32 if split == "train" else 8))
            )
        counts[split]["used_for_this_run"] = len(datasets[split])
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        revision=a.revision,
        trust_remote_code=False,
        use_safetensors=True,
        device_map={"": 0},
        dtype=torch.float16,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.float16,
        ),
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model)
    model = get_peft_model(
        model,
        LoraConfig(
            r=16,
            lora_alpha=32,
            lora_dropout=0.05,
            target_modules=[
                "q_proj",
                "k_proj",
                "v_proj",
                "o_proj",
                "gate_proj",
                "up_proj",
                "down_proj",
            ],
            bias="none",
            task_type="CAUSAL_LM",
        ),
    )
    model.print_trainable_parameters()

    def collate(batch):
        width = max(len(x["input_ids"]) for x in batch)
        return {
            key: torch.tensor(
                [
                    x[key]
                    + [
                        (
                            -100
                            if key == "labels"
                            else 0
                            if key == "attention_mask"
                            else tokenizer.pad_token_id
                        )
                    ]
                    * (width - len(x[key]))
                    for x in batch
                ]
            )
            for key in ("input_ids", "attention_mask", "labels")
        }

    args = TrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=a.epochs,
        max_steps=a.max_steps,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=8,
        learning_rate=2e-4,
        warmup_ratio=0.03,
        lr_scheduler_type="cosine",
        fp16=True,
        bf16=False,
        gradient_checkpointing=True,
        optim="paged_adamw_8bit",
        logging_steps=10,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        save_total_limit=2,
        label_names=["labels"],
        prediction_loss_only=True,
        report_to="none",
        seed=42,
        data_seed=42,
    )
    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=datasets["train"],
        eval_dataset=datasets["validation"],
        data_collator=collate,
    )
    result = trainer.train()
    trainer.save_model(str(out))
    tokenizer.save_pretrained(str(out))
    write_json(
        out / "run.json",
        {
            "model": MODEL_ID,
            "revision": getattr(model.config, "_commit_hash", None),
            "parameters": vars(a),
            "length_audit": counts,
            "manifest_sha256": digest(PROCESSED / "manifest.json"),
            "metrics": result.metrics,
            "packages": __import__("subprocess").check_output(
                [__import__("sys").executable, "-m", "pip", "freeze"], text=True
            ),
        },
    )


if __name__ == "__main__":
    main()
