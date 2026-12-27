"""Local-only demo: lazy Qwen generation plus separately reviewable SQL execution."""

import os
import threading

from .data import PROCESSED, database_path, sqlite_file, verify_prepared
from .executor import SQLRejected, check_sql, execute_sql
from .repair import improve_prediction
from .schema import extract_schema


def build_demo(adapter=None, mac=False):
    import json

    import gradio as gr

    schemas = {}
    if (PROCESSED / "manifest.json").is_file():  # Spider is optional for the app.
        verify_prepared()
        schemas = json.loads((PROCESSED / "schemas.json").read_text())
    model = None
    lock = threading.Lock()

    def locate(db, own_file):
        if own_file:
            return sqlite_file(own_file)
        if not db:
            raise ValueError("Open a SQLite file first")
        return database_path(db)

    def generate(db, own_file, question, prune, repair=False):
        nonlocal model
        try:
            path = locate(db, own_file)
            schema = extract_schema(path) if own_file else schemas[db]
            if not schema:
                raise ValueError("This database has no tables")
            with lock:
                if model is None:
                    from .inference import load_predictor

                    model = load_predictor(adapter, mac=mac)
                sql = model.predict(question, schema, prune)
                status = "SQL generated."
                if repair:
                    sql, edits = improve_prediction(model, path, schema, question, sql)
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

    def run(db, own_file, sql):
        try:
            result = execute_sql(locate(db, own_file), sql, max_rows=500)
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
            "# Text to SQL\nOpen your own SQLite database or pick a Spider one. Generate SQL, review it, and run it safely.\nModel: "
            + label
        )
        own_file = gr.File(
            label="Your SQLite database (opened read-only, stays on this computer)",
            file_types=[".sqlite", ".sqlite3", ".db", ".db3"],
            height=120,
        )
        db = gr.Dropdown(
            sorted(schemas),
            value="department_management" if schemas else None,
            label="Spider database (used when no file is open)",
            visible=bool(schemas),
        )
        question = gr.Textbox(
            label="Question",
            value="How many heads of the departments are older than 56?"
            if schemas
            else "",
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
            value="SELECT count(*) FROM head WHERE age > 56" if schemas else "",
        )
        run_button = gr.Button("Run SQL")
        result = gr.Dataframe(label="Results", interactive=False)
        status = gr.Textbox(label="Status", interactive=False)
        generate_button.click(
            generate, [db, own_file, question, prune, repair], [sql, status]
        )
        run_button.click(run, [db, own_file, sql], [result, status])
        gr.on(
            [db.change, own_file.change],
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
