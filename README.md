# AskQL: text-to-SQL with a fine-tuned local model

Ask a question about your database in plain words. AskQL writes the SQL, runs it on your data and shows the real result as a sentence, a table or a chart. Everything runs on your own Mac, so your data never leaves it.

![The AskQL home page, with a question, its SQL and the real result](docs/home.jpg)

## What it does

- **Shows its work.** Every answer comes with its SQL. Marks show which words of the question became which part of the query, and you can edit the SQL and run it again.
- **Understands follow-ups.** After "Compare India and Japan by number of PhD jobs", you can just ask "What about Germany?"
- **Draws charts.** Matplotlib charts are chosen to suit the result. Charts and tables can be downloaded.
- **Builds a dashboard.** It looks at the connected database and picks useful numbers and charts.
- **Works with other databases.** Connect any SQLite file up to 1 GB. The tables are read from the file, not written into the code.

| Ask | Dashboard |
|---|---|
| ![A follow-up question with its SQL and answer](docs/ask.jpg) | ![The automatic dashboard](docs/dashboard.jpg) |

## How it works

1. **Read the structure.** AskQL reads the tables, columns and links from the database.
2. **Complete the question.** The original Qwen model turns a follow-up into a full question and checks that the data covers it.
3. **Write the SQL.** The fine-tuned LoRA adapter is switched on and writes the query.
4. **Check it.** Failed queries, wrong joins and repeated rows are sent back to the model with a hint, up to two times.
5. **Run it.** The query runs on a read-only connection with a time limit.
6. **Show it.** Numbers in the answer sentence are compared with the result. If they don't match, a plain sentence made by code is shown instead.

## Results

The base model is Qwen3.5-4B. These tests use questions that were not in the training data. An answer counts as correct when its query returns the same result as the reference query.

| Test, model only | Original | Fine-tuned |
|---|---:|---:|
| New questions on the jobs database | 14 of 25 | **20 of 25** |
| Spider, databases not used in training | 206 of 300 | **211 of 300** |
| Two made-up databases | **33 of 40** | 29 of 40 |

- **It learned the jobs database** without losing its general SQL skill on Spider. The Spider difference is too small to count as an improvement.
- **It got slightly weaker on the made-up databases**, mostly on questions that join several tables.
- **The checks in step 4 help with that.** On a separate test of 30 multi-table questions, they raised the fine-tuned model from 20 to 26 correct.

Every question and answer is saved in [training/results](training/results).

## Run it

You need a Mac with Apple Silicon, Python 3.12 and about 4 GB of free disk space. It was built and tested on an M5 with 16 GB of memory.

1. Get the project and install the packages:

   ```bash
   git clone https://github.com/aaayushsinghal/text-to-sql-lora.git
   cd text-to-sql-lora
   python3.12 -m venv .venv-v1
   .venv-v1/bin/pip install -r requirements.txt
   ```

2. Download the base model once (3 GB). The trained adapter is already included.

   ```bash
   .venv-v1/bin/hf download mlx-community/Qwen3.5-4B-MLX-4bit --local-dir models/qwen3.5-4b-mlx-4bit
   ```

3. Choose a database. The jobs database is not included because it is 2.4 GB, so use your own SQLite file or make a small sample:

   ```bash
   mkdir -p data
   .venv-v1/bin/python -c "import sys; sys.path.insert(0, 'training'); import final_questions; final_questions.build_farms('data/farms.db')"
   echo "JOBS_DB_PATH=data/farms.db" > .env
   ```

4. Start the website. It opens at http://127.0.0.1:8000.

   ```bash
   ./run_website.command
   ```

You can also ask questions in the terminal with `./ask.command`. All settings are explained in [.env.example](.env.example).

## Training

| | |
|---|---|
| Method | LoRA, rank 16, on the top 16 of 32 layers |
| Data | 3,500 questions: 1,300 on the jobs table and 2,200 on Spider databases |
| Against forgetting | Where the original model already answered a Spider question correctly, its own answer was the training target |
| Chosen version | Step 600 of 871, picked on separate practice questions |
| Hardware | MacBook Air M5, 16 GB, using MLX on Metal |

The jobs data is the [Job Dataset](https://www.kaggle.com/datasets/ravindrasinghrana/job-description-dataset) from Kaggle, cleaned into one table of 1,615,940 rows. It is computer-generated, so its numbers say nothing about the real job market. The training scripts are included, but they need that database and Spider, which are not.

## Safety

- The database is opened read-only. Deleting, changing or attaching data is blocked, also in SQL you type yourself.
- The website only listens on your own computer and refuses requests from other sites.
- Settings live in `.env`, and saved questions in `data/app`. Git ignores both.

## Limits

- **It can be wrong.** About 1 in 5 new jobs questions got the wrong SQL in the test above, and a wrong answer can look normal. Check the SQL before relying on a result.
- **Multi-table questions are the hardest.**
- **The coverage check is careful.** In a small trial it stopped all 15 questions the data couldn't answer, but also doubted 6 of 60 that it could. "Answer anyway" gets past it.
- **SQLite and Apple Silicon only.**

## Project structure

| Path | What it is |
|---|---|
| `web/` | The website: server, model, charts, dashboard and pages |
| `answer.py`, `checks.py`, `relationships.py` | Turning a question into checked SQL |
| `database.py`, `schema.py` | Read-only connection and reading the structure |
| `training/` | Training data, training, tests and saved results |
| `models/qwen3.5-4b-jobs-lora-2/` | The trained adapter |
| `tests/` | 62 automatic tests |

Run the tests with:

```bash
.venv-v1/bin/python -m unittest discover tests
```

## Versions

- **Version one** (this branch): the website and the fine-tuned Qwen3.5-4B.
- **[Version zero](https://github.com/aaayushsinghal/text-to-sql-lora/tree/v0)**: the first project, a fine-tuned Qwen2.5-Coder-1.5B tested on all 1,034 Spider development questions.

## Credits

- [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) by Alibaba, in the [MLX version](https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit) (Apache 2.0)
- [Spider](https://github.com/taoyds/spider) text-to-SQL dataset
- Code: [MIT License](LICENSE)
