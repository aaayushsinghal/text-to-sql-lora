"""Ask the database a question in English. Shows the SQL and the answer."""

import os
import readline  # noqa: F401  (lets you edit your question with the arrow keys)
import shutil
import sys
import warnings
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "training"))

from answer import answer  # noqa: E402
from database import Database, DatabaseError, QueryFailed, QueryTimeout, Settings  # noqa: E402
from evaluate import MODEL, write_sql  # noqa: E402
from mlx_lm import load  # noqa: E402
from schema import Schema  # noqa: E402

LORA = ROOT / "models/qwen3.5-4b-jobs-lora-2"


def text(value):
    """Make one value easy to read on one line."""
    if value is None:
        return "-"
    if isinstance(value, float):
        value = f"{value:.2f}".rstrip("0").rstrip(".")
    value = " ".join(str(value).split())
    return value if len(value) <= 40 else value[:37] + "..."


def show(names, rows, more):
    """Print the result as a table that fits the window."""
    if not rows:
        print("No matching rows.")
        return
    names = [n if len(n) <= 40 else "result" for n in names]
    if len(names) == 1 and len(rows) == 1:
        print("Answer:", text(rows[0][0]))
        return
    table = [names] + [[text(v) for v in row] for row in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(names))]
    room, fit = shutil.get_terminal_size((100, 20)).columns, 0
    while fit < len(names) and sum(widths[: fit + 1]) + 2 * fit <= room:
        fit += 1
    fit = max(fit, 1)
    for i, row in enumerate(table):
        print("  ".join(v.ljust(w) for v, w in zip(row[:fit], widths)).rstrip())
        if i == 0:
            print("  ".join("-" * w for w in widths[:fit]))
    if more:
        print(f"(Showing the first {len(rows)} rows. There are more.)")
    if fit < len(names):
        print(f"(Showing {fit} of {len(names)} columns. Widen the window to see more.)")


def ask(db, schema, write, question):
    """Answer one question. Database problems are explained, and the program carries on."""
    try:
        if schema.refresh():
            print("(The database structure changed, so I read it again.)")
        found = answer(write, db, schema, question)
        if found.first_sql:
            print("(The first SQL had a mistake, so I corrected it.)")
        print(f"\nSQL: {found.sql}\n")
        show(*found.result)
        if found.warning:
            print(f"({found.warning})")
    except KeyboardInterrupt:
        print("[stopped]")
    except QueryTimeout as problem:
        show_sql(problem)
        print(problem, "Try a simpler question.")
    except QueryFailed as problem:
        show_sql(problem)
        print(problem, "Try asking in different words.")
    except DatabaseError as problem:
        show_sql(problem)
        print(problem)


def show_sql(problem):
    """Print the SQL that caused a problem, if there was one."""
    if getattr(problem, "sql", ""):
        print(f"\nSQL: {problem.sql}\n")


def show_tables(schema):
    """Read the structure again and print it."""
    try:
        schema.refresh(force=True)
        for table, columns in schema.tables.items():
            print(f"\n{table}: {', '.join(name for name, _ in columns)}")
        if schema.links:
            print("\nLinks: " + ", ".join(f"{t}.{c} = {o}.{k}" for t, c, o, k in schema.links))
    except DatabaseError as problem:
        print(problem)


def main():
    for needed in (MODEL, LORA):
        if not needed.exists():
            raise SystemExit(f"Missing: {needed}")
    with Database(Settings.load()) as db:  # checked before the slower model load
        schema = Schema(db)
        schema.refresh()
        print("Loading the model...")
        model, tokenizer = load(str(MODEL), adapter_path=str(LORA))

        def write(question, tables, previous):
            return write_sql(model, tokenizer, question, tables, previous)

        print("Ready. Ask a question, type 'tables' to see the tables, or 'q' to quit.")
        while True:
            question = input("\nYou: ").strip()
            if question.lower() in ("q", "quit", "exit"):
                break
            if question.lower() == "tables":
                show_tables(schema)
            elif question:
                ask(db, schema, write, question)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except DatabaseError as problem:
        raise SystemExit(f"Database problem: {problem}")
    print("\nBye!")
