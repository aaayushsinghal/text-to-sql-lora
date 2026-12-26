# Local 8-bit Qwen on Apple M5

## Stage 16 · Spider development evaluation on 17 December 2026

The full and pilot adapters each answered all 1,034 questions in the original Spider dev file. Its 20 databases were held out of both training and internal validation. The runs used the same 8-bit Qwen base, prompt, complete schemas, greedy decoding, and Stage 15 repairs on Apple M5. Both sets of predictions were collected before scoring. The metric is local SQLite execution agreement on the official split. No official test-suite or leaderboard evaluation was performed.

| Adapter | With repairs | Raw SQL | Recovered by repairs | Prediction errors after repairs |
|---|---:|---:|---:|---:|
| Full, 5,967 examples | 696/1,034 (67.31%) | 641 (61.99%) | 55 | 46 |
| Pilot, 500 examples | 705/1,034 (68.18%) | 641 (61.99%) | 64 | 53 |

With repairs, 53 questions matched only for the full adapter and 62 only for the pilot. The pilot led by 9 matches, or 0.87 percentage points. A paired bootstrap with 5,000 whole-database draws gave a 95% interval of −3.05 to +1.63 points for full minus pilot. The ranking across databases remains uncertain. The pilot used a shorter training token limit as well as fewer examples.

**Large results.** Both models generated exactly the reference query on dev IDs 455 and 456. Each returns 20,662 rows. The frozen 10,000-row limit counted both reference failures as misses for both adapters. A separate replay of all saved queries used a 25,000-row cap and reversible text decoding for malformed UTF-8. It verified the two matches and left all other outcomes unchanged. In that replay the full adapter matched 698/1,034 (67.50%) with repairs and the pilot matched 707/1,034 (68.38%). Both matched 643/1,034 (62.19%) without repairs.

All 4,136 primary outcomes reproduced on replay. Both adapters and app launchers remain unchanged. Keep the held-out comparison fixed and use internal validation for further development.

[Search all 1,034 questions](stage16/review.html) · [Paired results](stage16/comparison.json) · [Replay verification](stage16/verification.json) · [Large-result check](stage16/row-limit-check.json)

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

[Search all questions](stage15/review.html) · [Paired comparison](stage15/comparison.json) · [Replay checks](stage15/verification.json)

## Stage 14 · Full local training completed on 16 December 2026

Double-click `run_mac_full.command` to open the full model on [port 7861](http://127.0.0.1:7861). The original launchers keep using the 500-example pilot on port 7860. Each launcher runs locally and uses the same frozen 8-bit Qwen2.5-Coder-1.5B-Instruct base. Quit with Control+C in the corresponding Terminal window.

The new LoRA adapter trained from the base on an Apple M5 using MLX Metal. It completed one epoch across 5,967 distinct examples in 44 minutes 43 seconds, with 1,492 AdamW updates and 4.496 GB peak MLX memory. The 3,072-token limit covered all eligible examples. The longest had 2,832 tokens. SQLite rejected three training targets. ID 3153 referenced a missing table and IDs 4513 and 4514 placed ORDER BY before INTERSECT. The six queries above the audit's result limit passed planning and stayed in training. All raw records remain unchanged.

Mean SQL-token loss across the same 16 monitoring questions fell from 0.3386 to 0.1634. The pilot ended at 0.1660. On three previously reviewed pilot errors, the new model matched one directly and all three with the existing repair option. These checks verify inference and execution. They do not establish an accuracy improvement. The 1,034 official dev questions were held out until Stage 16.

[Training verification](mac-8bit-full-verified.json) · [App verification](mac-8bit-full-ui.json) · [Training log](mac-8bit-full.log)

## Pilot · 15 December 2026

The 500-example pilot completed on 15 December 2026. Double-click `run_mac.command` in the project to run the trained app. Open http://127.0.0.1:7860 if the browser does not open automatically. Choose a database, type a question, select **Generate SQL**, review the SQL, and select **Run SQL**. For the default question the trained model generated a count of department heads older than 56 and SQLite returned **5**.

## Stage 13 update · 16 December 2026

[All 46 cases](stage13-review.html) · [Paired results](stage13-comparison.json) · [App checks](stage13-ui-smoke.json)

The same pilot with optional inference repairs went from 54 to 67 matches on the first 100 and from 65 to 71 on the next 100. The first sample guided the changes. Both samples share the internal validation pool. These measurements used the pilot before full training. The next priority is testing whether generated SQL captures the intended meaning across different database contents.

## Matched internal validation

The two runs used the same 100 questions from 18 databases held out of training, the same 8-bit model revision, full schemas and greedy decoding. The metric measures agreement with reference SQL on the supplied SQLite database.

| Outcome | Base | With LoRA |
|---|---:|---:|
| Correct result | 51 | 54 |
| Executed with a different result | 25 | 29 |
| Execution errors | 24 | 17 |
| Of those errors, missing column | 24 | 16 |

The adapter fixed 11 answers and lost 8 previously correct answers. This sample shows a net gain of three matches. It is too small to establish an improvement across Spider. The 1,034 official dev questions were held out until Stage 16.

## Training details

The pilot used 500 distinct examples from the 5,970-example fitting split. The sampler skipped 42 examples longer than 1,024 tokens while filling the pilot. The run used a frozen 8-bit MLX Qwen2.5-Coder-1.5B-Instruct base and 311,296 trainable LoRA parameters. AdamW updated the adapter 125 times. The run lasted 594 seconds with peak MLX allocation of 3.17 GB. Mean answer-token loss on a separate check of 16 internal validation examples fell from 0.339 to 0.166. The 16 examples can overlap the 100-question comparison.

The local launcher uses `models/qwen-mac-8bit` with `models/mac-8bit-pilot`. The adapter ZIP is a backup of the learned weights, configuration and training log. It requires the matching base. The loader verifies the adapter checksum and checks the loaded weights against the saved tensors. All 28 project tests passed offline. The app generated and executed SQL on the trained model through the local Gradio interface.

To repeat training or use all eligible examples, see the local training section in README.md. The earlier 4-bit attempt stopped before producing an adapter. Its intermediate files are outside the project.


---

# Original integration record — 7 December 2026

Implemented in the existing `~/Documents/text-to-sql-lora` folder. All six practice scripts and all raw data are preserved. No actual QLoRA training has run.

## Completed implementation

- Spider loader and real SQLite schema extraction; tables.json cross-check.
- Seed-42 database-disjoint internal split: 5,970 fitting examples across 119 databases; 1,030 validation examples across 21 databases.
- Official dev: 1,034 questions across 20 separate databases, reserved for final evaluation. No official-dev model inference has run.
- Shared Qwen chat prompt, assistant-only labels, explicit exclusion of overlong examples.
- Optional lexical schema pruning with FK bridge preservation; disabled by default.
- Base and PEFT-adapter inference, deterministic generation, model/data/package provenance.
- Read-only SQL validation and execution, query deadlines, default-deny authorization, result limits.
- Local execution-agreement evaluator with per-question predictions/errors and report-comparison checks.
- Gradio interface, command-line workflow, dependency files and Mac environment lock snapshot.
- QLoRA training script and Colab notebook, Drive save/download and adapter return instructions.

## Verification

- 28 automated tests passed. Includes blocked writes/multiple statements/unsafe functions, timeout and row limits, duplicate/order-sensitive result comparison, FK bridges, prompt label masking with the real tokenizer, tiny untrained adapter save/load, interface result/rejection handling, split separation, and dataset tampering detection.
- Dependency consistency, Python compilation, notebook structure and every notebook code cell checked.
- Reference-query execution audit: all 1,030 internal validation queries execute; 5,961 of 5,970 fitting references execute under the configured audit limits. This is an infrastructure audit, not a model score.
- Full natural-language → base Qwen → SQL → read-only execution interface check returns count 5; an attempted DROP is rejected and shown as a friendly status.
- Original-file checksum verification: all 929 files unchanged, including data and practice scripts. The environment was populated with required libraries.
- The pinned real tokenizer accepts the training template. At max length 2,048: 5,888 of 5,970 fitting examples fit; all 1,030 internal validation examples fit. The 82 excluded IDs are recorded in `token-length-audit.json`.
- Two non-failing library warnings during tests concern FastAPI telemetry deprecation and the deliberately tiny adapter fixture's missing remote model config.

## Actual base-model check

The pinned Qwen model was downloaded and its full weight-file SHA-256 verified. A real FP16 Apple MPS run on the fixed seed-42 **five-question internal-validation smoke sample** completed: 3/5 execution matches, one valid-but-wrong result and one SQL execution error, with zero generation or gold-reference errors. This tiny smoke sample verifies the pipeline; **60% is not an estimate of full Spider performance or a fine-tuning result**. Full per-question predictions and errors are saved in `baseline-validation-mac-smoke.json`. The 100-question matched baseline/adapter comparison is prepared in Colab and has not run.

## Decisions and known data issues

1. Use only train_spider.json for internal fitting/validation. Leave train_others and test files unused and preserved.
2. Hold out databases rather than individual questions. Never tune prompts, hyperparameters or checkpoints using official dev.
3. Use actual SQLite metadata without content rows. Exclude SQLite-internal tables, including sqlite_sequence present in soccer_1 metadata.
4. Keep full schemas for the first reproducible experiment. Pruning is a separate optional experiment and must be applied consistently.
5. Freeze a model commit and direct library versions. Record exact installed packages and dataset hashes. Refuse stale/tampered prepared data and mismatched comparison reports.
6. Initial QLoRA defaults: rank 16, alpha 32, dropout 0.05, seven attention/MLP projections, NF4 double quantization, FP16 compute, one epoch, batch 1 with accumulation 8, learning rate 2e-4, 2,048-token training budget. Select checkpoint by internal validation loss.
7. Do not silently truncate SQL. Exclude long examples and report counts. A positive max-steps run uses at most 32 fitting and 8 validation examples as an explicitly bounded smoke test, in its own output directory.
8. Nine fitting gold references fail this audit: one refers to missing Ref_Company_Types, two have SQLite-invalid ORDER BY placement around INTERSECT, and six exceed the 10,000-row result cap. Raw labels remain unchanged; these known source-data issues are retained in the initial fitting corpus and documented rather than silently repaired. Full details are in gold-audit-train.json.
9. Metric is local execution agreement on the supplied database instance, preserving duplicates and output column order; gold top-level ORDER BY requires matching row order. It is not official Spider exact match/test-suite accuracy. Errors remain in the denominator. Empty-result coincidences and equivalent column permutations are limitations.
10. The interface is a local demo for trusted Spider databases. SQLite limits are defense in depth, not an OS memory/process boundary for public multi-user hosting.

## Original Colab plan (superseded by local MLX training)

The optional Colab path uses an NVIDIA GPU. Its smoke cell checks the real 4-bit training stack; only the separate full run can create the actual trained adapter. CUDA/bitsandbytes execution, optimizer behavior, training duration, real adapter quality and before/after GPU evaluation remain unverified until then. No improvement, fine-tuning result or official-dev score is claimed.

Return the trained adapter ZIP plus baseline/adapter reports. Colab automatically preserves the adapter and reports in Drive. See COLAB.md for exact upload paths, cells and Mac installation commands.
