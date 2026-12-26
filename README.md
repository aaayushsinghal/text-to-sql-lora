# Text-to-SQL LoRA

Natural-language question → real SQLite schema → Qwen chat prompt → SQL → read-only validation/execution → results.

The existing `src/` learning scripts, `setup_check.py`, `data/company.db` and all raw Spider files are preserved. New application code lives in `text2sql/`.

## Stage 16 · Spider development evaluation on 17 December 2026

The full and pilot adapters each answered all 1,034 questions in the original Spider dev file. Its 20 databases were held out of both training and internal validation. The runs used the same 8-bit Qwen base, prompt, complete schemas, greedy decoding, and Stage 15 repairs on Apple M5. Both sets of predictions were collected before scoring. The metric is local SQLite execution agreement on the official split. No official test-suite or leaderboard evaluation was performed.

| Adapter | With repairs | Raw SQL | Recovered by repairs | Prediction errors after repairs |
|---|---:|---:|---:|---:|
| Full, 5,967 examples | 696/1,034 (67.31%) | 641 (61.99%) | 55 | 46 |
| Pilot, 500 examples | 705/1,034 (68.18%) | 641 (61.99%) | 64 | 53 |

With repairs, 53 questions matched only for the full adapter and 62 only for the pilot. The pilot led by 9 matches, or 0.87 percentage points. A paired bootstrap with 5,000 whole-database draws gave a 95% interval of −3.05 to +1.63 points for full minus pilot. The ranking across databases remains uncertain. The pilot used a shorter training token limit as well as fewer examples.

**Large results.** Both models generated exactly the reference query on dev IDs 455 and 456. Each returns 20,662 rows. The frozen 10,000-row limit counted both reference failures as misses for both adapters. A separate replay of all saved queries used a 25,000-row cap and reversible text decoding for malformed UTF-8. It verified the two matches and left all other outcomes unchanged. In that replay the full adapter matched 698/1,034 (67.50%) with repairs and the pilot matched 707/1,034 (68.38%). Both matched 643/1,034 (62.19%) without repairs.

All 4,136 primary outcomes reproduced on replay. Both adapters and app launchers remain unchanged. Keep the held-out comparison fixed and use internal validation for further development.

[Search all 1,034 questions](reports/stage16/review.html) · [Paired results](reports/stage16/comparison.json) · [Replay verification](reports/stage16/verification.json) · [Large-result check](reports/stage16/row-limit-check.json)

To verify the saved results in this project without generating new predictions, use the following commands from the project root.

```bash
.venv/bin/python -m scripts.stage16_verify
.venv/bin/python -m scripts.stage16_row_limit
.venv/bin/python -m scripts.stage16_report
```

The original run used `scripts.stage16_run --final` with tasks `full`, `pilot`, then `score`, followed by `scripts.stage16_compare` and the verification commands above. The protocol records the hashes of the existing Stage 15 settings and files. Prediction checkpoints are local to dev and require matching settings and row order. The verifier replays the saved SQL using the original read-only executor.

## Stage 15 · Matched comparison on 16 December 2026

All three 8-bit Qwen configurations answered the same 1,030 internal validation questions across 21 databases on Apple M5. Each assisted result started from the paired raw prediction. Accuracy measures agreement with the reference query’s SQLite results on the supplied database. Query failures count as misses.

| Model | Raw SQL | With repairs | Failed queries before → after |
|---|---:|---:|---:|
| Original Qwen | 573 (55.6%) | 678 (65.8%) | 212 → 45 |
| Pilot, 500 examples | 612 (59.4%) | 718 (69.7%) | 190 → 55 |
| Full, 5,967 examples | 599 (58.2%) | 721 (70.0%) | 188 → 42 |

The pilot led on raw SQL by 13 matches over the full adapter. With repairs the full adapter gained 65 and lost 62 compared with the pilot. Its three-match lead is small. The 95% database bootstrap intervals for both differences include zero. The full adapter used a larger token limit as well as more training examples. Keep both checkpoints and the existing launchers.

The 663-question subset excludes both prior samples, all 16 loss-monitor IDs and matching normalized questions or same-database reference queries. With repairs, original Qwen matched 433 (65.3%), the pilot 461 (69.5%) and the full adapter 465 (70.1%). The same database pool is represented. This check helps assess dependence on questions reviewed during repair development.

All 6,180 outcomes reproduced on replay, including all errors. All five previous sets of 100 saved predictions reproduced exactly. Spider dev was held out until Stage 16.

[Search all questions](reports/stage15/review.html) · [Paired comparison](reports/stage15/comparison.json) · [Replay checks](reports/stage15/verification.json)

To reproduce Stage 15 in a separate directory, run the following from the project root. Progress is saved every ten questions. Reuse the same directory to resume an interrupted run with unchanged models, data and code.

```bash
export HF_HUB_OFFLINE=1
for model in full pilot base; do
  .venv/bin/python -m scripts.stage15_run "$model" --out reports/stage15-repeat || break
done
.venv/bin/python -m scripts.stage15_compare --directory reports/stage15-repeat
.venv/bin/python -m scripts.stage15_verify --directory reports/stage15-repeat
.venv/bin/python -m scripts.stage15_report --directory reports/stage15-repeat
```

## Stage 14 · Full local training completed on 16 December 2026

Double-click `run_mac_full.command` to open the full model on [port 7861](http://127.0.0.1:7861). The original launchers keep using the 500-example pilot on port 7860. Each launcher runs locally and uses the same frozen 8-bit Qwen2.5-Coder-1.5B-Instruct base. Quit with Control+C in the corresponding Terminal window.

The new LoRA adapter trained from the base on an Apple M5 using MLX Metal. It completed one epoch across 5,967 distinct examples in 44 minutes 43 seconds, with 1,492 AdamW updates and 4.496 GB peak MLX memory. The 3,072-token limit covered all eligible examples. The longest had 2,832 tokens. SQLite rejected three training targets. ID 3153 referenced a missing table and IDs 4513 and 4514 placed ORDER BY before INTERSECT. The six queries above the audit's result limit passed planning and stayed in training. All raw records remain unchanged.

Mean SQL-token loss across the same 16 monitoring questions fell from 0.3386 to 0.1634. The pilot ended at 0.1660. On three previously reviewed pilot errors, the new model matched one directly and all three with the existing repair option. These checks verify inference and execution. They do not establish an accuracy improvement. The 1,034 official dev questions were held out until Stage 16.

The verified adapter is in `models/mac-8bit-full`. See [training checks](reports/mac-8bit-full-verified.json) and [app checks](reports/mac-8bit-full-ui.json). To repeat the training in a new directory, use the following command from the project root.

```bash
HF_HUB_OFFLINE=1 caffeinate -i .venv/bin/python -u -m text2sql.train_mac --examples 0 --max-length 3072 --check-targets --expect-count 5967 --monitor-max-length 1024 --output models/mac-8bit-full-repeat
```

The monitor limit keeps the pilot's 16 validation examples fixed. It does not limit training. Checkpoints are saved every 100 examples and at the end. The most recent optimizer state is stored separately. Run `.venv/bin/python -m scripts.verify_full_mac` to recheck the original full adapter, exact selection, pilot checksum, and three raw questions. This script targets the original full run.

## Original pilot on Apple Silicon

Double-click `run_mac.command` in the project and open http://127.0.0.1:7860. The launcher uses the trained MLX adapter in `models/mac-8bit-pilot` and the local 8-bit Qwen2.5-Coder-1.5B-Instruct base in `models/qwen-mac-8bit`. To close the server, press Control+C in its Terminal window.

On this Mac, the dependencies, dataset and pinned base weights are already installed. To reproduce the pilot in a new folder, use the following commands from the project root.

```bash
source .venv/bin/activate
python -m text2sql.train_mac --examples 500 --output models/mac-8bit-repeat
python -m text2sql.cli ui --mac --adapter models/mac-8bit-repeat
```

The Mac trainer freezes Qwen’s 8-bit weights and fits rank-8 LoRA weights on the query and value projections of the last eight layers. It uses the full schema and the same chat template as the app. Training scores only the SQL answer and its chat ending. The trainer samples without replacement using seed 42 and skips sequences longer than 1,024 tokens. It records the IDs in `run.json`, saves intermediate weights every 100 examples, and checks loss on 16 internal validation examples. Each training run needs its own output directory. To train for one pass over every eligible fitting example use `--examples 0` with a fresh path. Use `--max-length 2048` for broader coverage at higher memory cost.

To compare two runs, use the same internal validation questions and inference settings. Pick new report names when repeating an evaluation.

```bash
python -m text2sql.cli evaluate --mac --limit 100 --output reports/base-repeat.json
python -m text2sql.cli evaluate --mac --adapter models/mac-8bit-repeat --limit 100 --output reports/tuned-repeat.json
python -m scripts.compare_reports reports/base-repeat.json reports/tuned-repeat.json
```

For a fresh Apple Silicon environment install `requirements-mac.txt`, prepare Spider as below, and cache the pinned weights once with `python -c "from huggingface_hub import snapshot_download; from text2sql import MODEL_ID, MODEL_REVISION; snapshot_download(MODEL_ID, revision=MODEL_REVISION, allow_patterns=['*.json','*.txt','model.safetensors'])"`. Conversion uses local files. The trainer and app require a working Metal GPU. The MLX adapter uses `adapters.safetensors` with its own config and run metadata. Keep the adapter and its matching 8-bit base together.

## Stage 13 — SQL repair and error review

Open [the 46-case review](reports/stage13-review.html) for diagnoses, SQL, and remaining errors. The Mac app enables **Repair generated SQL** by default. Untick it to see the raw model output. The app checks generated names against SQLite, follows unambiguous foreign keys, and performs limited read-only lookups to match capitalization. It asks the same model for one new query when SQLite still cannot resolve an identifier. Review the SQL before clicking **Run SQL**. Manual edits go straight through the original read-only guard without repair.

The 500-example adapter scored 54/100 raw and 67/100 assisted on the internal sample used to design the changes. On another 100 internal questions it scored 65/100 raw and 71/100 assisted. No original match was lost on either sample. These are local execution results for fixed weights. Matching results can hide logic mistakes, especially with negation and duplicate rows. Official dev was held out until Stage 16.

CLI inference and evaluation default to raw generation. Add `--repair` for assistance. Use the same setting for base and adapter comparisons. Run the following from the project root in the existing environment.

```bash
.venv/bin/python -m text2sql.cli infer --mac --adapter models/mac-8bit-pilot --repair --db student_assessment --question "What are the first and last names of all the candidates?"
.venv/bin/python -m scripts.stage13_eval --output-dir reports/stage13-replay
.venv/bin/python -m scripts.stage13_review
```

Replay uses both saved first attempts, checks their provenance and reruns the retry step locally on the Mac. Pick a new output directory each time. The review generator checks the archived Stage 13 reports, the human annotations and a separate synthetic counterexample. It rebuilds the historical review independently of replay. Keep the original validation misses out of training.

## Original Transformers base model on this Mac

```bash
cd ~/Documents/text-to-sql-lora
source .venv/bin/activate
# Already installed during integration; use uv if pip is absent:
uv pip install --python .venv/bin/python -r requirements.txt
python -m text2sql.cli prepare
python -m pytest -q
python -m text2sql.cli ui
```

The original `run_app.command` opens the trained Mac model by default once the pilot is complete. Use the explicit Python command above for the original base-model interface. Open http://127.0.0.1:7860. You can run the prefilled reference SQL immediately. “Generate SQL” loads the base Qwen model (approximately 3 GB download on first use). The base model is usable without training; correctness is not guaranteed. The UI is local only, no public sharing. Stop it with Ctrl+C.

```bash
python -m text2sql.cli infer --db department_management --question "How many heads of the departments are older than 56?"
python -m text2sql.cli evaluate --split validation --limit 100 --output reports/baseline-validation.json
```

Zero means all records: `--limit 0`. Baseline/adapter comparison must use identical sample IDs, schema pruning, quantization, generation settings and the same base revision. NVIDIA baseline and adapter runs in the notebook both use 4-bit weights; Mac runs without `--mac` use FP16 MPS, so do not compare Mac and Colab as a pure adapter effect.

## Optional Colab training with NVIDIA GPUs

Follow **COLAB.md** and `notebooks/01_qlora_colab.ipynb`. This separate workflow produces a PEFT adapter. A two-step smoke run verifies the GPU pipeline before a separate full run; it is not a useful trained model.

After downloading the adapter ZIP from Colab, extract it so `models/qwen-sql-adapter/adapter_config.json` exists, then:

```bash
python -m text2sql.cli ui --adapter models/qwen-sql-adapter
python -m text2sql.cli evaluate --adapter models/qwen-sql-adapter --split validation --limit 100 --output reports/adapter-validation-mac.json
```

Compare matching reports with `python -m scripts.compare_reports reports/baseline-validation.json reports/adapter-validation.json`. It rejects mismatched samples, model revisions, hardware, package versions or generation settings.

A Colab PEFT adapter directory must contain `adapter_config.json`, `adapter_model.safetensors`, tokenizer files and `run.json`. Do not rename a smoke adapter to claim full training.

## Data policy and evaluation

Only `train_spider.json` enters fitting or internal validation. A seed-42 split holds out 15% of **databases**, not random questions. Derived JSON and exact IDs/hashes are in `data/processed/manifest.json`. Official `dev.json` is reserved for final comparison. `train_others.json`, official test files and test databases are excluded from this first experiment and remain on disk.

`tables.json` is cross-checked with live SQLite table names (internal `sqlite_*` tables are excluded). Prompts use real column names/types, primary keys and foreign keys, without table data or gold SQL. Schema pruning ranks tables using only the question and schema and preserves FK bridge tables; it is experimental and disabled by default. It may remove relevant tables, so evaluate it on internal validation before deciding to use it.

Execution agreement compares result rows with duplicates preserved and column positions fixed. It ignores row order unless gold SQL has a top-level ORDER BY. Errors, timeouts and results above the row limit count as failures; gold errors remain in the denominator and are reported separately. Two empty results can agree accidentally. This is **local execution agreement on a single database instance**, not official Spider exact-match or test-suite accuracy. Never describe it as those official metrics. Use the official evaluator for publication-level claims.

After freezing choices on internal validation, explicitly opt into final dev:

```bash
python -m text2sql.cli evaluate --split dev --final --limit 0 --quantize --output reports/baseline-dev-final.json
python -m text2sql.cli evaluate --split dev --final --limit 0 --quantize --adapter models/qwen-sql-adapter --output reports/adapter-dev-final.json
```

Those two commands are for Colab/CUDA (`--quantize` is not for Mac). For the local 8-bit comparison, use `--mac` in place of `--quantize` for both commands and set the adapter to `models/mac-8bit-pilot`. Do not tune using dev afterwards.

## Code map

| File | What it does |
|---|---|
| `data.py`, `prepare.py` | Load records, confine database paths, split by database, record hashes |
| `schema.py` | Extract SQLite metadata, render schemas and optionally prune tables |
| `prompts.py` | Shared Qwen chat format; assistant-only training labels; explicit length exclusions |
| `executor.py` | Parse one SELECT/WITH, open read-only, deny writes/unsafe functions, enforce time/row limits |
| `evaluate.py` | Execute gold/predicted SQL and compare answers; retain per-example failures |
| `inference.py` | Load base model or PEFT adapter; deterministic greedy generation |
| `train_mac.py`, `mac.py` | MLX 8-bit LoRA training and Metal inference on Apple Silicon |
| `train.py` | NVIDIA NF4 QLoRA, LoRA rank 16, one epoch; choose checkpoint by internal validation loss |
| `ui.py`, `cli.py` | Local application and reproducible command-line workflows |

The optional Colab workflow keeps the base weights frozen and learns low-rank adapter weights in attention and MLP projections. Quantization stores the base in 4-bit NF4. Only assistant SQL tokens contribute to loss; schema/question/padding tokens use label -100. Overlong examples are excluded and counted rather than silently truncated. Validation loss selects checkpoints; execution agreement measures application behavior separately.

## Safety and limits

The executor combines SQL AST validation, a read-only URI, query-only mode, a default-deny SQLite authorizer, disabled extensions, a progress deadline and result limits. SQL cannot change the database. Default deadline is 2 seconds, result cap 10,000 (UI: 500). This local demo trusts the supplied Spider databases. A public service needs process isolation and memory/concurrency budgets; a progress deadline is not an OS memory limit.

Reports are never invented. `reports/gold-audit-*.json` checks reference queries against themselves and is plumbing verification, **not model accuracy**. `reports/STATUS.md` lists actual tests, decisions and blockers. See the original-file checksum manifest for preservation evidence.

Pinned library versions are in requirements files; the model revision is pinned in `text2sql/__init__.py`. Install on Python 3.11–3.13. Every inference report records the model commit and data manifest hash; training records package versions and length exclusions. Hardware nondeterminism can still cause differences.

## Sources

- [Qwen model and chat template](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct)
- [PEFT quantized training](https://huggingface.co/docs/peft/en/developer_guides/quantization)
- [Transformers Trainer API](https://huggingface.co/docs/transformers/v4.57.3/en/main_classes/trainer)
- [Pinned PyTorch CUDA wheels](https://pytorch.org/get-started/previous-versions/)
- [Spider official evaluation](https://github.com/taoyds/spider)
