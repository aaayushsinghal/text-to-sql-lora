"""The web server. It only listens on this computer.

A question goes through the same steps as in ask.py (schema, model, checks, read-only query).
Each step is sent to the page as it happens, one JSON object per line.
"""

import csv
import io
import json
import os
import queue
import re
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from answer import answer
from database import ROOT, Database, DatabaseError, DatabaseUnavailable, QueryBlocked, QueryFailed, QueryTimeout, Settings
from schema import Schema
from web import charts, explore, results
from web.engine import Cancelled, ModelUnavailable
from web.store import Store, new_id

MAX_ROWS = 200  # most rows kept and shown for one question
MAX_EXPORT = 100_000  # most rows in a downloaded table
MAX_UPLOAD = 1024 * 1024 * 1024
LOCAL = {"127.0.0.1", "localhost", "[::1]"}


class Remembered:
    """Remembers slow results until the database file changes."""

    def __init__(self, most=400):
        self.items, self.most, self.lock = OrderedDict(), most, threading.Lock()

    def get(self, key, make):
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
        value = make()
        with self.lock:
            self.items[key] = value
            while len(self.items) > self.most:
                self.items.popitem(last=False)
        return value


class NotCovered(Exception):
    """The question is about something the data doesn't hold."""


class TimedDatabase(Database):
    """Also measures how long the queries of a question took."""

    seconds = 0.0

    def query(self, sql):
        begun = time.monotonic()
        try:
            return super().query(sql)
        finally:
            self.seconds += time.monotonic() - begun


def create_app(engine, folder=ROOT / "data/app", settings=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
    app.json.ensure_ascii = False
    settings = settings or Settings.load()
    store = Store(folder / "workspace.db")
    store.set_main_source(settings.path)
    uploads = folder / "databases"
    remembered = Remembered()
    reading, drawing = threading.Lock(), threading.Lock()  # one at a time is faster, and Matplotlib needs it

    # ---- safety ----
    @app.before_request
    def only_this_computer():
        """Stop other websites from reaching this server through the browser."""
        host = re.sub(r":\d+$", "", request.host)
        if host not in LOCAL:
            abort(403)
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            abort(403)
        if request.method not in ("GET", "HEAD") and request.headers.get("X-AskQL") != "1":
            abort(403)

    @app.after_request
    def safe_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store" if request.path.startswith("/api/") else "no-cache")
        return response

    @app.errorhandler(DatabaseError)
    def database_problem(problem):
        return jsonify(error=tidy(problem), kind=kind_of(problem)), 503 if isinstance(problem, DatabaseUnavailable) else 422

    @app.errorhandler(HTTPException)
    def web_problem(problem):
        text = {403: "This request isn't allowed.", 404: "That isn't here any more.", 413: "This file is too big. The limit is 1 GB."}
        return jsonify(error=text.get(problem.code, "The request wasn't understood."), kind="request"), problem.code

    @app.errorhandler(Exception)
    def unexpected(problem):
        app.logger.exception("Unexpected problem")
        return jsonify(error="Something went wrong in the app. The terminal shows the details.", kind="app"), 500

    # ---- helpers ----
    def source(key):
        return store.source(key) or abort(404)

    def database(found, max_rows=MAX_ROWS):
        return TimedDatabase(replace(settings, path=ROOT / found["path"], max_rows=max_rows))

    def version(found):
        """Changes whenever the database file changes."""
        try:
            details = (ROOT / found["path"]).stat()
        except OSError as problem:
            raise DatabaseUnavailable(f"The database file {found['name']} can't be found.") from problem
        return found["id"], details.st_mtime_ns, details.st_size

    def body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else abort(400)

    def text_from(data, name, most):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > most:
            abort(400)
        return value.strip()

    def study(found):
        def look():
            with database(found) as db:
                schema = Schema(db)
                schema.refresh()
                tables = explore.study(db, schema)
                return {
                    "tables": tables, "links": schema.links, "tiles": explore.plan(tables),
                    "suggestions": explore.suggestions(tables), "example": explore.example(db, tables),
                }
        return remembered.get(("study", *version(found)), look)

    def tile(found, number):
        tiles = study(found)["tiles"]
        if not 0 <= number < len(tiles):
            abort(404)

        def run():
            wanted = tiles[number]
            of = f"{explore.VERSION} {version(found)[1:]} {wanted['sql']}"
            with reading:
                filled = store.tile(found["id"], of, wanted["title"])
                if filled is None:
                    with database(found) as db:
                        filled = explore.fill(db, wanted)
                    store.save_tile(found["id"], of, wanted["title"], filled)
            return {**filled, "id": number}
        return remembered.get(("tile", number, *version(found)), run)

    def picture(chart, key):
        """Send a chart as an image, drawn for the asked width."""
        width = min(max(request.args.get("w", 760, type=int), 280), 1400) // 20 * 20
        download = "download" in request.args
        image = remembered.get(("picture", key, width, download), lambda: draw_one(chart, width, download))
        response = Response(image, mimetype="image/png")
        if download:
            response.headers["Content-Disposition"] = f'attachment; filename="{file_name(chart["title"])}.png"'
        return response

    def draw_one(chart, width, solid):
        with drawing:
            return charts.draw(chart, width, solid)

    def finish(card, db, schema, sql, result, words):
        """Fill in everything a card shows about its result."""
        names, rows, more = result
        noun = noun_for(sql, schema)
        total = results.count_all(db, sql) if more else len(rows)
        chart = None if more and len(names) > 1 else results.choose_chart(names, rows, noun)
        card.update(
            sql=sql, columns=[results.heading(n, noun) for n in names], names=names,
            kinds=results.kinds(names, rows), rows=[[safe(v) for v in row] for row in rows],
            total=total, more=more, chart=chart, used=results.used_names(sql, schema.tables),
            answer=words(names, rows, total, noun), error=None)
        return card

    # ---- pages ----
    @app.get("/")
    @app.get("/ask")
    @app.get("/ask/<key>")
    @app.get("/dashboard")
    @app.get("/data")
    def page(key=None):
        return send_from_directory(ROOT / "web/static", "index.html")

    @app.get("/static/<path:name>")
    def static_file(name):
        return send_from_directory(ROOT / "web/static", name)

    # ---- state ----
    @app.get("/api/status")
    def status():
        return jsonify(model=engine.state, problem=engine.error, sources=[{"id": s["id"], "name": s["name"], "uploaded": bool(s["uploaded"])} for s in store.sources()])

    @app.get("/api/sources/<key>")
    def source_details(key):
        found = source(key)
        started = time.monotonic()
        known = study(found)
        path = ROOT / found["path"]
        return jsonify(
            id=key, name=found["name"], file=path.name, bytes=path.stat().st_size, uploaded=bool(found["uploaded"]),
            seconds=round(time.monotonic() - started, 3), limit=settings.timeout,
            suggestions=known["suggestions"], example=known["example"],
            **explore.describe(known["tables"], known["links"]))

    @app.post("/api/sources")
    def add_source():
        sent = request.files.get("file") or abort(400)
        name = re.sub(r"\.(db|sqlite3?|db3)$", "", os.path.basename(sent.filename or ""), flags=re.I).strip()[:60] or "Database"
        uploads.mkdir(parents=True, exist_ok=True)
        name = name.replace("_", " ")
        name = name[0].upper() + name[1:]
        key = new_id()
        path = uploads / f"{key}.db"
        try:
            if sent.stream.read(16) != b"SQLite format 3\x00":
                raise DatabaseUnavailable("This isn't a SQLite database. Choose a .db, .sqlite or .sqlite3 file.")
            sent.stream.seek(0)
            sent.save(path)
            path.chmod(0o600)
            with Database(replace(settings, path=path)) as db:  # checks that it opens and has a table
                Schema(db).refresh()
        except DatabaseError:
            path.unlink(missing_ok=True)
            raise
        store.add_source(key, name, path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
        return jsonify(id=key, name=name), 201

    @app.delete("/api/sources/<key>")
    def remove_source(key):
        found = source(key)
        if not found["uploaded"]:
            abort(403)  # only our own copies can be removed, never the main database
        store.remove_source(key)
        (uploads / f"{key}.db").unlink(missing_ok=True)
        return "", 204

    # ---- asking ----
    @app.post("/api/ask")
    def ask():
        data = body()
        question, found = text_from(data, "question", 500), source(text_from(data, "source", 40))
        notebook = data.get("notebook") or new_id()
        if not re.fullmatch(r"[0-9a-f]{12}", str(notebook)):
            abort(400)
        old = store.notebook(notebook)
        if old and old["source"] != found["id"]:
            abort(400)
        earlier = [(c["question"], c["full"]) for c in (old or {"cards": []})["cards"] if not c.get("error")]
        anyway = data.get("anyway") is True  # the user wants an answer even though the data may not cover it
        events, cancelled = queue.Queue(), threading.Event()
        send = lambda step, **more: events.put({"step": step, **more})
        card = {"id": new_id(), "question": question, "full": question, "created": results.now(), "sql": "", "first_sql": "", "warning": "", "edited": False, "seconds": {}}

        def work():
            if cancelled.is_set():
                return
            started = time.monotonic()
            try:
                send("reading")
                with database(found) as db:
                    schema = Schema(db)
                    tables = schema.text()
                    things = list(schema.tables)
                card["full"] = engine.complete_question(earlier, question, things, cancelled)
                if card["full"] != question:
                    send("understood", full=card["full"])
                if not anyway:
                    send("checking")
                    covered, about = engine.fits(card["full"], tables, cancelled)
                    if not covered:
                        raise NotCovered(about)
                tries, writing = 0, 0.0

                def write(full, tables, previous):
                    nonlocal tries, writing
                    tries += 1
                    send("writing", attempt=tries, reason=previous[1] if previous else "")
                    begun = time.monotonic()
                    sql = engine.write_sql(full, tables, previous, lambda text: send("sql", text=text), cancelled)
                    writing += time.monotonic() - begun
                    send("running")
                    return sql

                with database(found) as db:
                    schema = Schema(db)
                    given = answer(write, db, schema, card["full"])
                    sql, result = results.improve(db, given.sql, given.result)
                    card["seconds"]["query"] = round(db.seconds, 2)
                    card.update(first_sql=given.first_sql, warning=given.warning)
                    send("explaining")
                    ask_model = lambda q, table: engine.in_words(q, table, cancelled)
                    finish(card, db, schema, sql, result, results.sentence if anyway else lambda *a: results.in_words(ask_model, card["full"], *a))
                    if anyway and not card["warning"]:
                        card["warning"] = "Your data may not cover this question. Check that the SQL looks up what you meant."
                card["seconds"]["model"] = round(writing, 2)
            except Cancelled:
                return
            except NotCovered as problem:
                rows = f"Each row in your data is about {str(problem).lower()}. " if str(problem) else ""
                card["error"] = {"text": "", "kind": "not_covered", "help": f"{rows}Ask about something under Tables, or get an answer anyway if you think it's there."}
            except DatabaseError as problem:
                card.update(sql=getattr(problem, "sql", "") or card["sql"], error={"text": tidy(problem), "kind": kind_of(problem), "help": help_for(problem)})
            except ModelUnavailable as problem:
                send("failed", error=str(problem))
                return
            except Exception:
                app.logger.exception("The question failed")
                send("failed", error="Something went wrong while answering. The terminal shows the details.")
                return
            card["seconds"]["all"] = round(time.monotonic() - started, 2)
            if cancelled.is_set():
                return
            store.add_card(notebook, found["id"], card)
            send("done", card=card, notebook=notebook)

        try:
            waiting = engine.submit(work)
        except ModelUnavailable as problem:
            return jsonify(error=str(problem), kind="model"), 503

        def stream():
            try:
                yield json.dumps({"step": "waiting", "ahead": waiting - 1, "loading": engine.state == "loading"}) + "\n"
                while True:
                    try:
                        event = events.get(timeout=0.7)
                    except queue.Empty:
                        yield "\n"  # lets us notice when the page has gone
                        if engine.state == "failed":
                            yield json.dumps({"step": "failed", "error": engine.error}) + "\n"
                            return
                        continue
                    yield json.dumps(event, ensure_ascii=False) + "\n"
                    if event["step"] in ("done", "failed"):
                        return
            finally:
                cancelled.set()
        return Response(stream(), mimetype="application/x-ndjson", headers={"X-Accel-Buffering": "no"})

    @app.post("/api/cards/<key>/sql")
    def run_edited(key):
        """Run SQL the user changed. It goes through the same read-only connection."""
        card = store.card(key) or abort(404)
        sql = text_from(body(), "sql", 20_000)
        found = source(card.pop("source"))
        card.pop("notebook")
        with database(found) as db:
            schema = Schema(db)
            schema.refresh()
            result = db.query(sql)
            spent = round(db.seconds, 2)
            finish(card, db, schema, sql, result, results.sentence)
        card.update(edited=True, warning="", first_sql="", seconds={"query": spent, "all": spent})
        store.update_card(card)
        return jsonify(card)

    @app.delete("/api/cards/<key>")
    def delete_card(key):
        return ("", 204) if store.delete_card(key) else abort(404)

    @app.get("/api/cards/<key>/chart.png")
    def card_chart(key):
        card = store.card(key) or abort(404)
        if not card.get("chart"):
            abort(404)
        return picture(card["chart"], (key, card["sql"]))

    @app.get("/api/cards/<key>/table.csv")
    def card_table(key):
        card = store.card(key) or abort(404)
        with database(source(card["source"]), MAX_EXPORT) as db:
            names, rows, _ = db.query(card["sql"])
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([for_spreadsheet(n) for n in names])
        writer.writerows([for_spreadsheet(v) for v in row] for row in rows)
        return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="{file_name(card["full"])}.csv"'})

    # ---- notebooks ----
    @app.get("/api/sources/<key>/notebooks")
    def notebooks(key):
        return jsonify(store.notebooks(source(key)["id"]))

    @app.get("/api/notebooks/<key>")
    def notebook(key):
        return jsonify(store.notebook(key) or abort(404))

    @app.patch("/api/notebooks/<key>")
    def rename_notebook(key):
        return ("", 204) if store.rename(key, text_from(body(), "title", 80)) else abort(404)

    @app.delete("/api/notebooks/<key>")
    def delete_notebook(key):
        return ("", 204) if store.delete_notebook(key) else abort(404)

    # ---- dashboard ----
    @app.get("/api/sources/<key>/tiles")
    def tiles(key):
        return jsonify([{k: t[k] for k in ("id", "kind", "title")} for t in study(source(key))["tiles"]])

    @app.get("/api/sources/<key>/tiles/<int:number>")
    def one_tile(key, number):
        filled = tile(source(key), number)
        chart = filled.get("chart")
        table = None
        if chart:
            table = [chart["labels"], chart["series"][0]["values"]] if chart["type"] != "histogram" else [chart["values"], chart["weights"]]
        return jsonify({**{k: v for k, v in filled.items() if k != "chart"}, "has_chart": bool(chart), "table": table})

    @app.get("/api/sources/<key>/tiles/<int:number>/chart.png")
    def tile_chart(key, number):
        found = source(key)
        chart = tile(found, number).get("chart") or abort(404)
        return picture(chart, ("tile", number, *version(found)))

    return app


def tidy(problem):
    """The settings name means nothing to someone using the website."""
    return str(problem).replace(" Check JOBS_DB_PATH.", "")


def kind_of(problem):
    return {QueryBlocked: "blocked", QueryTimeout: "slow", QueryFailed: "sql", DatabaseUnavailable: "database"}.get(type(problem), "database")


def help_for(problem):
    return {
        "blocked": "AskQL can only read your data. Ask for something to look up instead.",
        "slow": "Try a narrower question, for example one country or one year.",
        "sql": "Try other words, or use the names shown under Tables. You can also fix the SQL yourself.",
        "database": "Check the connection on the Data page.",
    }[kind_of(problem)]


def noun_for(sql, schema):
    """What the rows are: 'jobs' if the SQL uses only that table."""
    used = [name for name in results.used_names(sql, schema.tables) if name in schema.tables]
    return explore.many(used[0]) if len(used) == 1 else "rows"


def safe(value):
    """A value that can be sent to the page."""
    if isinstance(value, bytes):
        return f"({len(value):,} bytes)"
    if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
        return None
    if isinstance(value, str) and len(value) > 600:
        return value[:600] + "…"
    return value


def for_spreadsheet(value):
    """Stop a spreadsheet from running text that looks like a formula."""
    if isinstance(value, bytes):
        return f"({len(value)} bytes)"
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def file_name(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:60] or "askql"
