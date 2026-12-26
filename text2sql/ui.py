"""Local-only demo: lazy Qwen generation plus separately reviewable SQL execution."""

import os
import threading

from .data import PROCESSED, database_path
from .executor import SQLRejected, check_sql, execute_sql
from .repair import improve_prediction


def build_demo(adapter=None, mac=False):
    import json

    import gradio as gr

    from .data import verify_prepared

    verify_prepared()
    schemas = json.loads((PROCESSED / "schemas.json").read_text())
    model = None
    lock = threading.Lock()

    def generate(db, question, prune, repair=False):
        nonlocal model
        try:
            with lock:
                if model is None:
                    from .inference import load_predictor

                    model = load_predictor(adapter, mac=mac)
                sql = model.predict(question, schemas[db], prune)
                status = "SQL generated."
                if repair:
                    path = database_path(db)
                    sql, edits = improve_prediction(
                        model, path, schemas[db], question, sql
                    )
                    if edits:
                        status = "Applied " + ", ".join(edits) + "."
                    try:
                        check_sql(path, sql)
                    except SQLRejected as exc:
                        return (
                            sql,
                            f"Still invalid. Edit the SQL before running it. {exc}",
                        )
            return sql, status + " Review it, then click Run SQL."
        except Exception as e:  # noqa: BLE001 -- Display model/SQL failures in the local UI.
            return "", f"Generation failed: {e}"

    def run(db, sql):
        try:
            result = execute_sql(database_path(db), sql, max_rows=500)
            return gr.Dataframe(
                value=[list(r) for r in result.rows],
                headers=result.columns,
                column_count=(len(result.columns), "dynamic"),
            ), f"{len(result.rows)} rows returned."
        except Exception as e:  # noqa: BLE001 -- Display model/SQL failures in the local UI.
            return gr.Dataframe(
                value=[], headers=["Result"], column_count=(1, "dynamic")
            ), f"Query rejected: {e}"

    label = "Qwen 1.5B + LoRA" if adapter else "Qwen 1.5B base"
    if mac:
        label += " · Apple GPU · MLX 8-bit"
    with gr.Blocks(title="Text to SQL") as demo:
        gr.Markdown(
            "# Text to SQL\nAsk a question about a Spider database. Generate SQL, review it, and run it safely.\nModel: "
            + label
        )
        db = gr.Dropdown(
            sorted(schemas), value="department_management", label="Database"
        )
        question = gr.Textbox(
            label="Question",
            value="How many heads of the departments are older than 56?",
        )
        prune = gr.Checkbox(value=False, label="Prune schema (experimental)")
        repair = gr.Checkbox(
            value=mac,
            label="Repair generated SQL",
            info="Check names and joins, look up value capitalization, and retry unresolved names once. Review the result before running.",
        )
        generate_button = gr.Button("Generate SQL")
        sql = gr.Code(
            label="SQL (editable)",
            language="sql",
            value="SELECT count(*) FROM head WHERE age > 56",
        )
        run_button = gr.Button("Run SQL")
        result = gr.Dataframe(label="Results", interactive=False)
        status = gr.Textbox(label="Status", interactive=False)
        generate_button.click(generate, [db, question, prune, repair], [sql, status])
        run_button.click(run, [db, sql], [result, status])
        db.change(
            lambda: (
                "",
                gr.Dataframe(value=[], headers=["Result"], column_count=(1, "dynamic")),
                "Database changed. Generate a new query.",
            ),
            outputs=[sql, result, status],
        )
    return demo


def launch(adapter=None, port=7860, mac=False):
    build_demo(adapter, mac).queue(default_concurrency_limit=1).launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        inbrowser=os.environ.get("TEXT2SQL_OPEN_BROWSER") == "1",
    )
