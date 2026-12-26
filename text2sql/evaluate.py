"""Local execution agreement; deliberately not the official Spider test-suite metric."""

from collections import Counter

from .data import database_path
from .executor import execute_sql, validate_sql


def equivalent(gold, predicted, ordered=False):
    if len(gold.columns) != len(predicted.columns):
        return False
    # Preserve column order and duplicate rows. SQLite numbers compare numerically.
    return (
        gold.rows == predicted.rows
        if ordered
        else Counter(gold.rows) == Counter(predicted.rows)
    )


def evaluate(rows, predictions, raw, timeout=2.0):
    if len(rows) != len(predictions):
        raise ValueError("Prediction count must match records exactly")
    details = []
    for row, sql in zip(rows, predictions):
        item = {
            "id": row["id"],
            "db_id": row["db_id"],
            "question": row["question"],
            "gold_sql": row["query"],
            "predicted_sql": sql,
            "correct": False,
        }
        try:
            path = database_path(row["db_id"], raw)
            gold = execute_sql(path, row["query"], timeout)
        except (ValueError, FileNotFoundError) as e:
            item.update(status="gold_error", error=str(e))
            details.append(item)
            continue
        try:
            pred = execute_sql(path, sql, timeout)
            ordered = validate_sql(row["query"]).args.get("order") is not None
            item.update(status="ok", correct=equivalent(gold, pred, ordered))
        except (ValueError, FileNotFoundError) as e:
            item.update(status="prediction_error", error=str(e))
        details.append(item)
    return {
        "metric": "local_execution_agreement",
        "count": len(rows),
        "correct": sum(d["correct"] for d in details),
        "accuracy": sum(d["correct"] for d in details) / len(rows) if rows else None,
        "gold_errors": sum(d["status"] == "gold_error" for d in details),
        "prediction_errors": sum(d["status"] == "prediction_error" for d in details),
        "details": details,
    }
