"""Tests for the website. The model is replaced by a stand-in, so these run in seconds."""

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from web.engine import ModelUnavailable, current_topic, keeps_words, points_back  # noqa: E402

from database import Database, Settings  # noqa: E402
from schema import Schema  # noqa: E402
from web import charts, explore, results  # noqa: E402
from web.server import create_app  # noqa: E402

HEAD = {"X-AskQL": "1"}


def make_shop(path):
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT, city TEXT, email TEXT);
        CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), price REAL, status TEXT, ordered_on TEXT);
    """)
    con.executemany("INSERT INTO customers VALUES (?, ?, ?, ?)", [(i, f"Person {i}", ["Delhi", "Pune", "Agra"][i % 3], f"p{i}@example.com") for i in range(1, 61)])
    con.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", [(i, i % 60 + 1, 10 + i % 40, ["paid", "sent", "late", "=1+1"][i % 4], f"2024-{i % 12 + 1:02d}-{i % 28 + 1:02d}") for i in range(1, 401)])
    con.commit()
    con.close()


class FakeEngine:
    """Answers with prepared SQL, on the same thread."""

    def __init__(self, sql="SELECT COUNT(*) FROM orders"):
        self.state, self.error, self.sql, self.earlier = "ready", "", sql, None
        self.words = "There are 400 orders."

    def submit(self, work):
        if self.state == "failed":
            raise ModelUnavailable(self.error)
        work()
        return 1

    def complete_question(self, earlier, message, things=(), cancelled=None):
        self.earlier = earlier
        return message

    def fits(self, question, tables, cancelled=None):
        return "weather" not in question, "an order"

    def write_sql(self, question, tables, previous=None, on_text=None, cancelled=None):
        on_text(self.sql)
        return self.sql

    def in_words(self, question, table, cancelled=None):
        return self.words


class WebTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "shop.db"
        make_shop(self.path)
        self.engine = FakeEngine()
        self.app = create_app(self.engine, self.folder / "app", Settings(self.path, 5, 20))
        self.web = self.app.test_client()

    def ask(self, question="How many orders are there?", **more):
        answer = self.web.post("/api/ask", json={"source": "main", "question": question, **more}, headers=HEAD)
        self.assertEqual(answer.status_code, 200, answer.data)
        return [json.loads(line) for line in answer.text.splitlines() if line.strip()]

    def card(self, sql, **more):
        self.engine.sql = sql
        return self.ask(**more)[-1]["card"]


class Asking(WebTest):
    def test_answer_is_the_real_result_and_is_saved(self):
        done = self.ask()[-1]
        self.assertEqual((done["step"], done["card"]["rows"], done["card"]["answer"]), ("done", [[400]], "There are 400 orders."))
        saved = self.web.get(f"/api/notebooks/{done['notebook']}").json
        self.assertEqual(saved["cards"], [done["card"]])

    def test_words_with_a_wrong_number_are_not_shown(self):
        self.engine.words = "There are 999 orders."
        self.assertEqual(self.ask()[-1]["card"]["answer"], "The answer is 400.")

    def test_earlier_questions_are_passed_on_without_failed_ones(self):
        book = self.ask()[-1]["notebook"]
        self.engine.sql = "SELECT nothing FROM orders"
        self.ask("a bad one", notebook=book)
        self.ask("What about Delhi?", notebook=book)
        self.assertEqual(self.engine.earlier, [("How many orders are there?",) * 2])

    def test_changing_data_is_blocked(self):
        before = self.path.read_bytes()
        for sql in ("DELETE FROM orders", "DROP TABLE orders", "UPDATE orders SET price = 0", "ATTACH '/tmp/x.db' AS x", "PRAGMA writable_schema = 1"):
            card = self.card(sql)
            self.assertEqual(card["error"]["kind"], "blocked", sql)
        self.assertEqual(self.path.read_bytes(), before)

    def test_wrong_sql_gives_a_helpful_error(self):
        card = self.card("SELECT nothing FROM orders")
        self.assertEqual((card["error"]["kind"], card["sql"]), ("sql", "SELECT nothing FROM orders"))

    def test_empty_result(self):
        card = self.card("SELECT status, COUNT(*) FROM orders WHERE price < 0 GROUP BY status")
        self.assertEqual((card["rows"], card["chart"], card["answer"]), ([], None, "Nothing in the data matches this question."))

    def test_long_results_are_cut_and_counted(self):
        card = self.card("SELECT * FROM orders")
        self.assertEqual((len(card["rows"]), card["total"], card["more"]), (200, 400, True))

    def test_questions_the_data_does_not_cover(self):
        done = self.ask("What is the weather?")[-1]
        self.assertEqual((done["card"]["error"]["kind"], done["card"]["sql"]), ("not_covered", ""))
        card = self.ask("What is the weather?", anyway=True)[-1]["card"]
        self.assertIsNone(card["error"])
        self.assertIn("may not cover", card["warning"])
        self.assertEqual(card["answer"], "The answer is 400.")  # plain, not in the model's words

    def test_model_missing(self):
        self.engine.state, self.engine.error = "failed", "The AI model is missing."
        answer = self.web.post("/api/ask", json={"source": "main", "question": "hi"}, headers=HEAD)
        self.assertEqual((answer.status_code, answer.json["error"]), (503, "The AI model is missing."))

    def test_edited_sql_runs_read_only(self):
        card = self.ask()[-1]["card"]
        path = f"/api/cards/{card['id']}/sql"
        new = self.web.post(path, json={"sql": "SELECT status, COUNT(*) FROM orders GROUP BY status"}, headers=HEAD).json
        self.assertEqual((len(new["rows"]), new["edited"], new["chart"]["type"]), (4, True, "bars"))
        refused = self.web.post(path, json={"sql": "DELETE FROM orders"}, headers=HEAD)
        self.assertEqual((refused.status_code, refused.json["kind"]), (422, "blocked"))

    def test_downloads(self):
        card = self.card("SELECT status, COUNT(*) FROM orders GROUP BY status")
        table = self.web.get(f"/api/cards/{card['id']}/table.csv").text
        self.assertIn("'=1+1,100", table)  # can't run as a formula in a spreadsheet
        chart = self.web.get(f"/api/cards/{card['id']}/chart.png?w=400")
        self.assertTrue(chart.data.startswith(b"\x89PNG"))


class Safety(WebTest):
    def test_other_websites_are_refused(self):
        self.assertEqual(self.web.get("/api/status", headers={"Host": "evil.com"}).status_code, 403)
        self.assertEqual(self.web.get("/api/status", headers={"Origin": "http://evil.com"}).status_code, 403)
        self.assertEqual(self.web.post("/api/ask", json={"source": "main", "question": "hi"}).status_code, 403)

    def test_files_outside_the_site_are_not_served(self):
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/..%2f..%2f.env"):
            self.assertEqual(self.web.get(path).status_code, 404, path)

    def test_connect_and_remove_a_database(self):
        def send(data, name="my_shop.db"):
            import io
            return self.web.post("/api/sources", data={"file": (io.BytesIO(data), name)}, headers=HEAD)
        self.assertEqual(send(b"not a database, just some text").status_code, 503)
        self.assertEqual(send(b"SQLite format 3\x00" + b"broken" * 50).status_code, 503)
        self.assertEqual(list((self.folder / "app/databases").iterdir()), [])
        added = send(self.path.read_bytes()).json
        self.assertEqual(added["name"], "My shop")
        self.assertEqual(self.web.get(f"/api/sources/{added['id']}").json["tables"][0]["rows"], 60)
        self.assertEqual(self.web.delete(f"/api/sources/{added['id']}", headers=HEAD).status_code, 204)
        self.assertEqual(list((self.folder / "app/databases").iterdir()), [])
        self.assertEqual(self.web.delete("/api/sources/main", headers=HEAD).status_code, 403)
        self.assertTrue(self.path.exists())

    def test_missing_database_file(self):
        self.path.unlink()
        answer = self.web.get("/api/sources/main")
        self.assertEqual((answer.status_code, answer.json["kind"]), (503, "database"))


class Exploring(WebTest):
    def test_dashboard_fits_the_database(self):
        tiles = self.web.get("/api/sources/main/tiles").json
        filled = [self.web.get(f"/api/sources/main/tiles/{t['id']}").json for t in tiles]
        titles = {t["title"]: t for t in filled}
        self.assertEqual(titles["Total orders"]["value"], 400)
        self.assertIn("Average price", titles)
        self.assertIn("Orders over time", titles)
        for t in filled:
            if t.get("has_chart"):
                self.assertEqual(self.web.get(f"/api/sources/main/tiles/{t['id']}/chart.png?w=500").status_code, 200, t["title"])

    def test_description_hides_personal_examples(self):
        info = self.web.get("/api/sources/main").json
        email = next(c for t in info["tables"] for c in t["columns"] if c["name"] == "email")
        self.assertEqual((email["private"], email["examples"]), (True, []))
        self.assertIn("Each order can point to one customer", info["links"][0]["text"])

    def test_dashboard_changes_when_the_data_changes(self):
        self.web.get("/api/sources/main/tiles/0")
        con = sqlite3.connect(self.path)
        con.execute("DELETE FROM orders WHERE id > 100")
        con.commit(); con.close()
        values = {t["title"]: self.web.get(f"/api/sources/main/tiles/{t['id']}").json.get("value") for t in self.web.get("/api/sources/main/tiles").json}
        self.assertEqual(values["Total orders"], 100)

    def test_empty_tables(self):
        path = self.folder / "empty.db"
        con = sqlite3.connect(path); con.execute("CREATE TABLE things(id INTEGER, name TEXT)"); con.commit(); con.close()
        with Database(Settings(path)) as db:
            schema = Schema(db); schema.refresh()
            tables = explore.study(db, schema)
        self.assertEqual((explore.plan(tables), explore.suggestions(tables)), ([], []))


class Pieces(unittest.TestCase):
    def test_follow_ups(self):
        for text in ("Show me only Engineering", "What is their average age?", "and Spain?", "what about Germany", "by work type"):
            self.assertTrue(points_back(text), text)
        self.assertTrue(points_back("compare with Japan", ["jobs"]))
        self.assertFalse(points_back("Jobs by minimum experience", ["jobs"]))
        for text in ("Compare Full-Time and Contract jobs by average salary", "How many jobs are there?", "Which 5 companies have the most job listings?", "How many jobs were posted each month?"):
            self.assertFalse(points_back(text), text)

    def test_only_the_current_topic_counts(self):
        a, b, c = ("How many jobs?",) * 2, ("and Japan?", "How many jobs in Japan?"), ("Which cities are biggest?",) * 2
        self.assertEqual(current_topic([a, b]), [a[1], b[1]])
        self.assertEqual(current_topic([a, b, c]), [c[1]])

    def test_a_rewrite_must_keep_the_users_words(self):
        self.assertTrue(keeps_words("what about Germany", "Which 5 companies have the most jobs in Germany?"))
        self.assertFalse(keeps_words("Jobs by minimum experience", "What is the average salary in India?"))
        self.assertFalse(keeps_words("top 3 only", "Which 5 companies have the most jobs?"))

    def test_the_ranking_value_is_added(self):
        self.assertEqual(results.with_ranking_value("SELECT a FROM t GROUP BY a ORDER BY COUNT(*) DESC LIMIT 5"), "SELECT a, COUNT(*) FROM t GROUP BY a ORDER BY COUNT(*) DESC LIMIT 5")
        for sql in ("SELECT a FROM t", "SELECT a, COUNT(*) FROM t GROUP BY a", "SELECT a FROM t GROUP BY a ORDER BY COUNT(*), SUM(b)", "SELECT a FROM t GROUP BY a ORDER BY a"):
            self.assertEqual(results.with_ranking_value(sql), "", sql)

    def test_chart_choice(self):
        pick = lambda names, rows: (results.choose_chart(names, rows) or {}).get("type")
        self.assertEqual(pick(["city", "COUNT(*)"], [("A", 1), ("B", 2)]), "bars")
        self.assertEqual(pick(["m", "COUNT(*)"], [(f"2024-{i:02d}", i) for i in range(1, 9)]), "line")
        self.assertEqual(pick(["age", "COUNT(*)"], [(i, i * 2) for i in range(20, 30)]), "histogram")
        self.assertEqual(pick(["age"], [(i % 9,) for i in range(50)]), "histogram")
        self.assertIsNone(pick(["name", "city"], [("A", "B"), ("C", "D")]))
        self.assertIsNone(pick(["COUNT(*)"], [(5,)]))
        two = results.choose_chart(["city", "type", "COUNT(*)"], [(c, t, 1) for c in ("A", "B") for t in ("x", "y", "z")])
        self.assertEqual((len(two["series"]), two["labels"]), (2, ["x", "y", "z"]))

    def test_charts_with_odd_values(self):
        for rows in ([("A", -5), ("B", 3)], [("A", 0), ("B", 0)], [("$x_1$ " * 12, 1.5), ("日本", 2)], [("A", 10**12), ("B", 1)]):
            chart = results.choose_chart(["name", "SUM(x)"], rows)
            for width in (300, 900):
                self.assertTrue(charts.draw(chart, width).startswith(b"\x89PNG"))

    def test_headings(self):
        for name, wanted in {"COUNT(*)": "Number of jobs", "AVG((salary_min + salary_max) / 2.0)": "Average salary", "job_title": "Job title",
                             "COUNT(DISTINCT job_portal)": "Number of job portal", "ROUND(AVG(price), 2)": "Average price", "substr(posting_date, 1, 7)": "Month"}.items():
            self.assertEqual(results.heading(name, "jobs"), wanted)


if __name__ == "__main__":
    unittest.main()
