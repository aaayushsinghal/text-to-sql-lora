"""Build the offline case review from the paired execution reports and human notes."""

import json
import sqlite3
from collections import Counter
from html import escape as esc
from pathlib import Path
from tempfile import TemporaryDirectory

from text2sql.data import ROOT, database_path
from text2sql.executor import execute_sql

REPORTS = ROOT / "reports"


def load(name):
    return json.loads((REPORTS / name).read_text())


def check_counterexample(row):
    """Test the 'never above 7' interpretation without touching Spider data."""
    with TemporaryDirectory() as directory:
        db = Path(directory) / "artists.sqlite"
        con = sqlite3.connect(db)
        try:
            con.executescript("""
                CREATE TABLE artist(artist_name TEXT, country TEXT);
                CREATE TABLE song(artist_name TEXT, rating INTEGER);
                INSERT INTO artist VALUES ('A','Bangladesh'), ('B','Bangladesh');
                INSERT INTO song VALUES ('A',6), ('A',9), ('B',6);
            """)
        finally:
            con.close()
        assert set(execute_sql(db, row["predicted_sql"]).rows) == {("A",), ("B",)}
        assert execute_sql(db, row["gold_sql"]).rows == [("B",)]


def render():
    groups = load("stage13-notes.json")
    scores = load("stage13-comparison.json")

    def cohort(label, variant):
        return {r["id"]: r for r in load(f"stage13-{label}-{variant}.json")["details"]}

    before = cohort("original100", "original")
    after = cohort("original100", "with_retry")
    fresh = cohort("fresh100", "with_retry")
    ids = [int(i) for g in groups.values() for i in g]
    assert len(ids) == len(set(ids)) == 46 and set(ids) == {
        i for i, x in before.items() if not x["correct"]
    }
    assert not fresh.keys() & before.keys()
    assert before.keys() == after.keys()
    check_counterexample(fresh[3628])
    for i in (1674, 3561, 3563):
        row = before[i]
        db = database_path(row["db_id"])
        gold = execute_sql(db, row["gold_sql"]).rows
        actual = execute_sql(db, row["predicted_sql"]).rows
        assert Counter(r[::-1] for r in actual) == Counter(gold) and Counter(
            actual
        ) != Counter(gold)
    for label, target in [
        ("original100", [54, 63, 65, 67]),
        ("fresh100", [65, 65, 66, 71]),
    ]:
        assert [v["correct"] for v in scores[label].values()] == target
        assert not scores[label]["with_retry"]["regressed"]
        for name, summary in scores[label].items():
            report = load(f"stage13-{label}-{name}.json")
            assert report["comparison"] == summary and report["gold_errors"] == 0
            assert report["correct"] == sum(r["correct"] for r in report["details"])
    overview = []
    sections = []
    for number, (group, notes) in enumerate(groups.items()):
        recovered = sum(after[int(i)]["correct"] for i in notes)
        overview.append(
            f'<tr><td><a href="#g{number}">{esc(group)}</a></td><td>{len(notes)}</td><td>{recovered}</td><td>{len(notes) - recovered}</td></tr>'
        )
        sections.append(f'<h3 id="g{number}">{esc(group)} · {len(notes)}</h3>')
        for key, note in notes.items():
            i = int(key)
            x, y = before[i], after[i]
            assert x["predicted_sql"] == y["original_sql"]
            label = (
                "Matches"
                if y["correct"]
                else ("Invalid" if y["status"] != "ok" else "Different result")
            )
            color = "ok" if y["correct"] else "miss"
            edits = ", ".join(y["actions"]) or "No change"
            sections.append(
                f'<details id="case{i}"><summary><b class="{color}">{label}</b> <small>#{i} · {esc(x["db_id"])}</small><br>{esc(x["question"])}</summary><p>{esc(note)}</p><p class="caption">{esc(edits)}</p>'
            )
            for title, row in (
                ("Original SQL", x),
                ("After repair", y),
                ("Reference SQL", None),
            ):
                if row is y and not y["actions"]:
                    continue
                sql = row["predicted_sql"] if row else x["gold_sql"]
                sections.append(f"<strong>{title}</strong><pre>{esc(sql)}</pre>")
                if row and row.get("error"):
                    sections.append(f'<p class="miss">{esc(row["error"])}</p>')
            sections.append("</details>")
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stage 13 | Text to SQL | 46 cases</title>
<style>
body{margin:0;background:#f7f8f5;color:#192e34;font:16px/1.55 -apple-system,BlinkMacSystemFont,Arial,sans-serif}
main{max-width:900px;padding:40px 5% 90px;margin:auto}h1,h2,h3{line-height:1.2;letter-spacing:-.025em}
h1{font-size:clamp(32px,5vw,53px);margin:.35em 0}h2{margin-top:2em}h3{margin-top:1.7em}
.caption,small{color:#51636a;font-size:14px}header{border-top:5px solid #087866;padding:19px 0}
a,.ok{color:#006e57}a{text-underline-offset:3px}.miss{color:#994619}
table{border-collapse:collapse;width:100%;font-size:clamp(13px,2vw,16px);font-variant-numeric:tabular-nums}
th,td{padding:10px 6px;text-align:right;border-bottom:1px solid #cdd9d7}th:first-child,td:first-child{text-align:left}
th{background:#e4edea}tr:last-child{font-weight:650}article{padding:3px 20px;background:#e4edea;border-left:4px solid #087866;margin:22px 0}
details{background:white;padding:14px 18px;border:1px solid #dbe3e1;margin:7px 0;border-radius:8px}
summary{cursor:pointer}summary b{padding-right:10px;font-size:14px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f4f3;padding:12px;font:14px/1.55 Menlo,monospace}
button{border:1px solid #a3b8b4;background:white;color:#126b5f;font:inherit;padding:6px 13px;border-radius:7px;cursor:pointer}
@media print{button{display:none}details{break-inside:avoid}body{background:white}}
</style><main><header><div class="caption">TEXT TO SQL &nbsp; / &nbsp; STAGE 13 &nbsp; / &nbsp; 16 DEC 2026</div>
<h1>What went wrong in 46 queries?</h1>
<p>The same 8-bit Qwen pilot matched 13 more answers on the original sample and six more on a second sample after SQL repair. Model weights stayed fixed. The largest remaining problem is SQL that runs but answers the wrong question.</p></header>
<table><thead><tr><th>Correct out of 100</th><th>Original sample</th><th>Second sample</th></tr></thead><tbody>
<tr><td>Raw 500-example LoRA pilot</td><td>54</td><td>65</td></tr>
<tr><td>+ Check names and joins</td><td>63</td><td>65</td></tr>
<tr><td>+ Match value capitalization</td><td>65</td><td>66</td></tr>
<tr><td>+ Retry unresolved names once</td><td>67</td><td>71</td></tr></tbody></table>
<p>Each row includes the steps above it. Both comparisons reuse the same first predictions. No previously matching answer became a mismatch. Errors fell from 17 to 2 on the original sample and from 16 to 5 on the second. Queries that ran but disagreed went from 29 to 31 and from 19 to 24 respectively.</p>
<article><p><strong>How much did the changes help?</strong> The original 100 informed the design. The second 100 offer a better check. Five of the six extra matches there came from retrying. Name and join edits alone made three additional queries run on that sample, with zero additional matches.</p></article>
<h2>Why the original answers missed</h2>
<p>Each case has one primary diagnosis. Some involve more than one mistake. A recovery means agreement with the reference on the supplied database.</p>
<table><thead><tr><th>Primary issue</th><th>Misses</th><th>Recovered</th><th>Left</th></tr></thead><tbody>"""
        + "".join(overview)
        + """<tr><td>Total</td><td>46</td><td>13</td><td>33</td></tr></tbody></table>
<h2>What to improve next</h2>
<ol><li><strong>Choose the right data.</strong> Test whether a short planning prompt helps Qwen identify the requested entity, the owner of each field, and the join keys. For example, case 1993 counts 11 stations when the question asks for 10 companies.</li>
<li><strong>Test meaning with small databases.</strong> On the second sample, case 3628 matched the reference for artists who never scored above 7. In a separate SQLite test, artist A scored 6 and 9, and B scored 6. The repaired SQL returned both because each had a low score. Only B qualified. Test negation, repeated rows, and stored totals with similar examples.</li>
<li><strong>Keep the score strict.</strong> Three results reproduce all values after swapping columns. Three more deserve a wording review. All six still count as misses. Use training-only examples for improvements. Freeze the changes before evaluating more internal questions, then compare base and pilot under the same settings before full training.</li></ol>
<h2>All 46 cases</h2><p>Open a question to see the diagnosis and SQL. The label reports the outcome after repair.</p>
<button onclick="document.querySelectorAll('details').forEach(d=>d.open=true)">Expand all</button>
<button onclick="document.querySelectorAll('details').forEach(d=>d.open=false)">Collapse all</button>
"""
        + "".join(sections)
        + """
<h2>How this was measured</h2><p>Qwen2.5-Coder-1.5B-Instruct, MLX 8-bit on Apple M5, a 500-example LoRA adapter, full schemas and greedy decoding. The initial 100 cover 18 internal validation databases. The second 100 cover 20 from the same validation pool. Seed 1301 excludes the first sample and training monitors by ID, normalized question, and normalized reference SQL within each database. The samples can share databases and related questions.</p>
<p>Local execution agreement compares values, column order and duplicate counts. Row order matters when the reference has an outer ORDER BY. The repair code sees the question, schema, SQLite errors and bounded capitalization lookups. It never receives reference answers. No official Spider dev results or full training results are reported here.</p></main></html>"""
    )


if __name__ == "__main__":
    (REPORTS / "stage13-review.html").write_text(render(), encoding="utf-8")
