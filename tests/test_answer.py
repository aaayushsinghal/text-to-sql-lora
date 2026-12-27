"""Run: .venv-v1/bin/python -m unittest discover tests"""

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from answer import answer
from checks import counted_thing, repeated_rows, repeats_in_count, shows_id
from database import Database, QueryBlocked, QueryFailed, Settings
from relationships import path, wrong_joins
from schema import Schema

RIGHT = "SELECT name FROM farms WHERE farm_id NOT IN (SELECT farm_id FROM harvests)"
WRONG = "SELECT name FROM farms WHERE farm_id NOT IN (SELECT harvest_id FROM harvests)"


class AnswerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        file = Path(folder.name) / "farm.db"
        con = sqlite3.connect(file)
        con.executescript("""
            CREATE TABLE farms(farm_id INTEGER, name TEXT);
            CREATE TABLE harvests(harvest_id INTEGER, farm_id INTEGER, boss_id INTEGER, kg INTEGER);
            CREATE TABLE sales(id INTEGER, harvest_id INTEGER, price REAL);
            CREATE TABLE bosses(id INTEGER, name TEXT);
            INSERT INTO farms VALUES (1, 'A'), (2, 'B'), (3, 'C');
            INSERT INTO harvests VALUES (1, 1, 900, 5), (2, 1, 901, 6), (3, 2, 902, 7);
            INSERT INTO sales VALUES (1, 1, 2.5), (2, 1, 3.5), (3, 3, 1.0);
            INSERT INTO bosses VALUES (1, 'X'), (2, 'Y');
        """)
        con.close()
        self.db = Database(Settings(file, 5, 50))
        self.addCleanup(self.db.close)
        self.schema = Schema(self.db)
        self.schema.refresh()
        self.asked = []

    def model(self, *replies):
        """A stand-in model that gives fixed replies."""
        replies = list(replies)

        def write(question, tables, previous):
            self.asked.append(previous)
            return replies.pop(0)

        return write

    def flagged(self, sql):
        return bool(wrong_joins(sql, self.schema.tables, self.schema.links))

    def test_links_are_found_and_confirmed_with_values(self):
        # boss_id looks like bosses.id, but its values don't exist there
        self.assertEqual(self.schema.links, [("harvests", "farm_id", "farms", "farm_id"), ("sales", "harvest_id", "harvests", "harvest_id")])
        self.assertIn("Links: harvests.farm_id = farms.farm_id", self.schema.text())

    def test_path_goes_through_the_table_in_between(self):
        self.assertEqual([p[0] for p in path(self.schema.links, "farms", "sales")], ["harvests", "sales"])
        self.assertEqual(path(self.schema.links, "farms", "bosses"), [])

    def test_wrong_joins_are_flagged(self):
        for sql in (
            WRONG,
            "SELECT * FROM farms f JOIN harvests AS h ON f.farm_id = h.harvest_id",
            "SELECT * FROM farms f, harvests h WHERE h.harvest_id = f.farm_id",
            'SELECT * FROM "farms" JOIN sales ON "farms"."farm_id" = sales.harvest_id',
        ):
            with self.subTest(sql):
                self.assertTrue(self.flagged(sql))

    def test_correct_or_unclear_joins_are_accepted(self):
        for sql in (
            RIGHT,
            "SELECT * FROM farms f JOIN harvests h ON f.farm_id = h.farm_id JOIN sales s ON s.harvest_id = h.harvest_id",
            "SELECT * FROM farms JOIN harvests USING (farm_id) WHERE kg = 5",
            "SELECT 'f.farm_id = h.harvest_id' FROM farms f, harvests h -- f.farm_id = h.harvest_id",
            "SELECT * FROM farms a JOIN farms b ON a.farm_id = b.farm_id",
            "SELECT * FROM (SELECT farm_id AS x FROM farms) q JOIN harvests h ON q.x = h.harvest_id",
            "SELECT", "", "FROM = = in ( select", "f.",
        ):
            with self.subTest(sql):
                self.assertFalse(self.flagged(sql))

    def test_good_sql_is_not_retried(self):
        found = answer(self.model(RIGHT), self.db, self.schema, "?")
        self.assertEqual((found.result[1], found.first_sql, len(self.asked)), ([("C",)], "", 1))

    def test_wrong_join_is_corrected(self):
        found = answer(self.model(WRONG, RIGHT), self.db, self.schema, "?")
        self.assertEqual((found.sql, found.first_sql, found.warning), (RIGHT, WRONG, ""))
        self.assertIn("harvests.farm_id = farms.farm_id", self.asked[1][1])

    def test_warns_when_the_second_try_is_no_better(self):
        for second in (WRONG, "SELECT nope", "DROP TABLE farms"):
            with self.subTest(second):
                found = answer(self.model(WRONG, second), self.db, self.schema, "?")
                self.assertEqual(found.sql, WRONG)
                self.assertTrue(found.warning)

    def test_error_messages_help_the_model(self):
        answer(self.model("SELECT price FROM farms", RIGHT), self.db, self.schema, "?")
        self.assertIn("price is in sales. Use these links: harvests.farm_id", self.asked[1][1])
        answer(self.model("SELECT harvests.kg FROM harvests h", RIGHT), self.db, self.schema, "?")
        self.assertIn("Write it as h.kg", self.asked[3][1])

    def test_two_failures_raise_the_first_error(self):
        with self.assertRaises(QueryFailed) as caught:
            answer(self.model("SELECT nope", "SELECT nope2"), self.db, self.schema, "?")
        self.assertEqual(caught.exception.sql, "SELECT nope")

    def test_blocked_sql_is_not_retried(self):
        with self.assertRaises(QueryBlocked):
            answer(self.model("DROP TABLE farms"), self.db, self.schema, "?")
        self.assertEqual(len(self.asked), 1)

    def test_id_instead_of_name(self):
        show = lambda question, sql: bool(shows_id(question, sql, self.schema))
        self.assertTrue(show("Which farms sold?", "SELECT farm_id FROM farms"))
        self.assertTrue(show("Which farms sold?", "SELECT h.farm_id AS farm, SUM(kg) FROM harvests h GROUP BY 1"))
        for question, sql in (
            ("Give the farm IDs", "SELECT farm_id FROM farms"),
            ("Which farms sold?", "SELECT farm_id, name FROM farms"),
            ("Which harvests were big?", "SELECT harvest_id FROM harvests"),  # harvests have no names
            ("How many farms?", "SELECT COUNT(farm_id) FROM farms"),
            ("?", "WITH x AS (SELECT 1) SELECT * FROM x"), ("?", ""), ("?", "SELECT 1"),
        ):
            with self.subTest(sql):
                self.assertFalse(show(question, sql))

    def test_repeated_counting(self):
        many = lambda question, sql: repeats_in_count(question, sql, self.schema)
        joined = "SELECT COUNT(*) FROM farms f JOIN harvests h ON f.farm_id = h.farm_id"
        self.assertIn("COUNT(DISTINCT f.farm_id)", many("How many farms harvested?", joined))
        self.assertIn("COUNT(DISTINCT farm_id)", many("How many farms harvested?", "SELECT COUNT(*) FROM harvests").replace("harvests.", ""))
        for question, sql in (
            ("How many harvests are there?", joined),
            ("How many farms are there?", "SELECT COUNT(*) FROM farms"),
            ("How many farms harvested?", joined.replace("*", "DISTINCT f.farm_id")),
            ("How many farms harvested?", joined + " GROUP BY f.name"),
            ("How many farms have harvests?", "SELECT COUNT(*) FROM farms WHERE farm_id IN (SELECT farm_id FROM harvests)"),
            ("What is the total?", joined),
        ):
            with self.subTest(question + sql):
                self.assertFalse(many(question, sql))
        self.assertIsNone(counted_thing("How many", self.schema))

    def test_repeated_rows(self):
        sql = "SELECT f.name FROM farms f JOIN harvests h ON f.farm_id = h.farm_id"
        twice, once = (["name"], [("A",), ("A",)], False), (["name"], [("A",), ("B",)], False)
        self.assertTrue(repeated_rows("Which farms harvested?", sql, twice))
        self.assertFalse(repeated_rows("Which farms harvested?", sql, once))
        self.assertFalse(repeated_rows("Show the farm of every harvest", sql, twice))

    def test_two_problems_are_fixed_one_after_the_other(self):
        middle, good = "SELECT farm_id FROM farms WHERE farm_id NOT IN (SELECT farm_id FROM harvests)", RIGHT
        start = middle.replace("(SELECT farm_id", "(SELECT harvest_id")
        found = answer(self.model(start, middle, good), self.db, self.schema, "Which farms never harvested?")
        self.assertEqual((found.sql, found.first_sql, found.warning), (good, start, ""))
        found = answer(self.model(start, middle, start), self.db, self.schema, "Which farms never harvested?")
        self.assertEqual(found.sql, middle)  # keeps the best one
        self.assertTrue(found.warning)


if __name__ == "__main__":
    unittest.main()
