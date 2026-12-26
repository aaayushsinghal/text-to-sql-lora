# Text-to-SQL with LoRA

Ask a question in plain English and get a SQL query you can review and run. The project fine-tunes a small open model, [Qwen2.5-Coder-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct), on the [Spider](https://github.com/taoyds/spider) dataset. Training and inference both run locally on an Apple Silicon Mac.

![The app turning a question into SQL and showing the result](docs/screenshot.png)

## How it works

1. **Read the schema.** The app reads the table names, columns and keys from the selected SQLite database.
2. **Generate SQL.** The question and schema go to the 8-bit Qwen model with a trained LoRA adapter.
3. **Repair.** The query is checked against the database. The app can fix a wrong table alias, add a missing join, correct capitalization, or ask the model to try once more.
4. **Review and run.** You can edit the SQL before running it. Only read-only queries are allowed, with time and row limits.

## Results

All models answered the same 1,034 Spider development questions. The 20 databases behind them were not used for training or validation. An answer counts as correct when its query returns the same result as the reference query.

| Model | Without repairs | With repairs |
|---|---:|---:|
| Original Qwen | 56.6% | 64.3% |
| **LoRA, 500 training examples** (used in the app) | 62.0% | **68.2%** |
| LoRA, 5,967 training examples | 62.0% | 67.3% |

- **LoRA training helped.** With repairs on, the 500-example adapter scored 3.9 points above original Qwen (95% interval: 0.9 to 6.9).
- **Repairs helped too.** They added 5 to 8 points, depending on the model.
- **More training data made no clear difference.** The gap between the two adapters is within the uncertainty of the test.

Full results: [original Qwen](reports/dev-base-mac.json) · [both adapters](reports/stage16/comparison.json) · [detailed work log](reports/STATUS.md)

## Training

| | |
|---|---|
| Method | LoRA, rank 8, on the query and value layers of the last 8 blocks |
| Trainable parameters | 311,296 |
| Data | Spider training set, split by database into training and validation |
| Hardware | Apple M5, using MLX |
| Time | About 10 minutes for 500 examples, 45 minutes for 5,967 |

## Run it

If the models are already in `models/`, double-click `run_mac.command` or run:

```bash
./run_mac.command
```

The app opens at http://127.0.0.1:7860.

### First-time setup

You need an Apple Silicon Mac and Python 3.11–3.13. The dataset and model files are too large for this repository.

1. Download [Spider](https://yale-lily.github.io/spider) and place its contents in `data/raw/spider/`, including the `database/` folder.
2. Install the packages and prepare the data:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements-mac.txt
   python -m text2sql.cli prepare
   ```

3. Download the base model (about 3 GB), then train the adapter:

   ```bash
   python -c "from huggingface_hub import snapshot_download; from text2sql import MODEL_ID, MODEL_REVISION; snapshot_download(MODEL_ID, revision=MODEL_REVISION, allow_patterns=['*.json','*.txt','model.safetensors'])"
   python -m text2sql.train_mac
   ```

### Tests and evaluation

```bash
python -m pytest -q
python -m text2sql.cli evaluate --mac --repair --adapter models/mac-8bit-pilot --limit 100 --output reports/my-run.json
```

## Project structure

| Path | Contents |
|---|---|
| `text2sql/` | The application: data preparation, prompts, training, inference, repairs, safe execution and UI |
| `scripts/` | Evaluation and comparison scripts |
| `tests/` | Automated tests |
| `reports/` | Saved predictions and results |
| `src/` | Early SQLite and dataset practice scripts |

`COLAB.md` and `notebooks/` contain an optional NVIDIA training route. It was not used for these results.

## Limitations

- About one answer in three is wrong, and a wrong query can still run without an error. Always review the SQL.
- Questions that need several joins, nested queries or "does not have" logic are the hardest.
- The app only lists the Spider databases.
- Accuracy is measured on one copy of each database, so some matches may be luck. These are not official Spider leaderboard scores.
