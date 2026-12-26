"""Build a single portable HTML review from the six verified execution reports."""

import argparse
from html import escape
from pathlib import Path

from scripts.stage15_compare import KEYS, MODELS, MODES, read, require
from scripts.stage15_run import DEFAULT
from text2sql.data import digest

LABEL = {"base": "Original Qwen", "pilot": "Pilot · 500", "full": "Full · 5,967"}
MODE = {"raw": "Raw SQL", "assisted": "With repairs"}
COHORT = {
    "all": "All validation questions",
    "exploratory": "Outside earlier reviews",
    "original100": "Original 100",
    "fresh100": "Second 100",
}


def pct(s):
    return f"{100 * s['accuracy']:.1f}%"


def table(headings, body):
    head = "".join(f"<th scope=col>{h}</th>" for h in headings)
    rows = "".join(
        "<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in body
    )
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def scores(group):
    result = []
    for model in MODELS:
        items = [group["scores"][f"{model}-{mode}"] for mode in MODES]
        row = [f"<strong>{LABEL[model]}</strong>"]
        for s in items:
            row.append(
                f"<strong>{pct(s)}</strong> <span>({s['correct']:,}/{s['count']:,})</span>"
            )
        change = items[1]["correct"] - items[0]["correct"]
        row.append(f"{change:+,}")
        result.append(row)
    return table(
        ["Model · examples", "Raw SQL", "With repairs", "Net matches from repairs"],
        result,
    )


def contrasts(group):
    result = []
    for left, right in (("full", "pilot"), ("full", "base"), ("pilot", "base")):
        for mode in MODES:
            item = group["pairs"][f"{left}-{mode}_vs_{right}-{mode}"]
            low, high = item["ci95_pp"]
            result.append(
                [
                    f"{left.title()} vs {right}",
                    MODE[mode],
                    item["gains"],
                    item["regressions"],
                    f"{item['delta_pp']:+.1f}",
                    f"{low:+.1f} to {high:+.1f}",
                ]
            )
    return table(
        ["Comparison", "Mode", "Gained", "Lost", "Δ points", "95% interval"], result
    )


def errors(group):
    body = []
    for model in MODELS:
        for mode in MODES:
            s = group["scores"][f"{model}-{mode}"]
            body.append(
                [
                    LABEL[model],
                    MODE[mode],
                    s["correct"],
                    s["executable_wrong"],
                    s["prediction_errors"],
                ]
            )
    return table(
        ["Model", "Mode", "Matched", "Different result", "Failed to run"], body
    )


def databases(group, mode):
    body = []
    for name, db in group["by_database"].items():
        s = [db["scores"][f"{m}-{mode}"] for m in MODELS]
        body.append(
            [
                escape(name),
                db["count"],
                *[pct(x) for x in s],
                f"{s[2]['correct'] - s[1]['correct']:+d}",
            ]
        )
    return table(
        [
            "Database",
            "Questions",
            "Original",
            "Pilot",
            "Full",
            "Full − pilot (matches)",
        ],
        body,
    )


def sql_block(label, sql):
    return f'<p class="label">{escape(label)}</p><pre>{escape(sql)}</pre>'


def case(rows, extra):
    r = rows["base-raw"]
    tags = ["other" if r["id"] in extra else "seen"]
    for mode in MODES:
        full = rows[f"full-{mode}"]["correct"]
        pilot = rows[f"pilot-{mode}"]["correct"]
        if full != pilot:
            tags.append(mode + ("-won" if full else "-lost"))
    if not rows["full-assisted"]["correct"]:
        tags.append("miss")
    if rows["full-assisted"]["correct"] and not rows["full-raw"]["correct"]:
        tags.append("fixed")
    details = []
    badges = []
    for model in MODELS:
        raw, assist = (rows[f"{model}-{mode}"] for mode in MODES)
        outcomes = []
        for d in (raw, assist):
            outcomes.append(
                "match" if d["correct"] else "error" if d["status"] != "ok" else "diff"
            )
        badges.append(
            f'<span>{model.title()} <b class="{outcomes[0]}">{outcomes[0]}</b> → <b class="{outcomes[1]}">{outcomes[1]}</b></span>'
        )
        details.append(sql_block(f"{LABEL[model]} · raw", raw["predicted_sql"]))
        if "error" in raw:
            details.append(f'<p class="error">{escape(raw["error"])}</p>')
        if assist["predicted_sql"] != raw["predicted_sql"]:
            details.append(
                sql_block(
                    "After " + ", ".join(assist["actions"]), assist["predicted_sql"]
                )
            )
            if "error" in assist:
                details.append(f'<p class="error">{escape(assist["error"])}</p>')
    return (
        f'<details class="case" data-tags="{" ".join(tags)}" data-db="{escape(r["db_id"])}">'
        f"<summary><small>#{r['id']} · {escape(r['db_id'])}</small> {escape(r['question'])}"
        f'<div class="badges">{"".join(badges)}</div></summary>'
        + sql_block("Reference SQL", r["gold_sql"])
        + "".join(details)
        + "</details>"
    )


def build(folder):
    data = read(folder / "comparison.json")
    verify = read(folder / "verification.json")
    groups = data["cohorts"]
    main = groups["all"]
    extra = set(groups["exploratory"]["sample_ids"])
    reports = {}
    for key in KEYS:
        path = folder / f"{key}.json"
        require(
            digest(path) == data["report_sha256"][key]
            and verify["replay"][key]["correct"] == main["scores"][key]["correct"],
            "Rerun the comparison and verification first.",
        )
        reports[key] = read(path)["details"]
    cases = "".join(
        case(dict(zip(KEYS, pair, strict=True)), extra)
        for pair in zip(*(reports[k] for k in KEYS), strict=True)
    )
    options = "".join(f"<option>{escape(db)}</option>" for db in main["by_database"])
    rest = "".join(
        f"<h3>{COHORT[k]} · {groups[k]['count']}</h3>" + scores(groups[k])
        for k in ("exploratory", "original100", "fresh100")
    )
    intro = []
    for mode in MODES:
        s = main["scores"]
        best = max(s[f"{m}-{mode}"]["correct"] for m in MODELS)
        winner = " and ".join(
            LABEL[m].split(" ·")[0]
            for m in MODELS
            if s[f"{m}-{mode}"]["correct"] == best
        )
        intro.append(
            f"<div><small>{MODE[mode]} · highest observed score</small><br><strong>{winner} &nbsp; {100 * best / main['count']:.1f}%</strong></div>"
        )
    raw_pair = main["pairs"]["full-raw_vs_pilot-raw"]
    repaired_pair = main["pairs"]["full-assisted_vs_pilot-assisted"]
    note = (
        f"<p><strong>Full model compared with pilot</strong> &nbsp; The difference was {raw_pair['net']:+d} matches on raw SQL "
        f"and {repaired_pair['net']:+d} after repairs. With repairs, the full model answered "
        f"{repaired_pair['gains']} questions the pilot missed and missed {repaired_pair['regressions']} that the pilot answered correctly.</p>"
    )
    if all(
        pair["ci95_pp"][0] <= 0 <= pair["ci95_pp"][1]
        for pair in (raw_pair, repaired_pair)
    ):
        note += "<p>Both intervals for the full model versus the pilot include zero. These data leave the ranking uncertain across databases.</p>"
    return (
        HEADER
        + "".join(intro)
        + "</section>"
        + scores(main)
        + note
        + """
<p>One question earns one match when the generated SQL returns the reference result in SQLite. The last column shows the change in correct answers after applying the same repair rules to each model’s first attempts.</p>
<h2>What changed on the same questions?</h2>
<p>The first model gained a match when only it was correct and lost one when only the second model was correct. Differences are percentage points.</p>"""
        + contrasts(main)
        + """
<p>Intervals come from 5,000 paired resamples of whole databases. They show how much the difference depends on which databases are represented. An interval crossing zero leaves the ranking uncertain. The 21 databases include related questions and paraphrases.</p>
<h2>Where did the errors occur?</h2>"""
        + errors(main)
        + """
<h2>How sensitive is the ranking to the sample?</h2>
<p>The earlier 200 questions include all 16 examples used for training loss checks. The first 100 informed the repairs. The 663-question check also removes 167 more rows sharing a normalized question or same-database reference SQL with those 200. It still draws from the same 21 databases.</p>"""
        + rest
        + """
<h2>Results by database</h2>
<p>Each percentage uses the number of questions in that database. The final column counts additional matches from the full adapter compared with the pilot.</p>"""
        + "".join(
            f'<details class="panel"><summary>{MODE[mode]}</summary>'
            + databases(main, mode)
            + "</details>"
            for mode in MODES
        )
        + """
<h2>How the comparison works</h2>
<p>All three used the same 8-bit Qwen2.5-Coder-1.5B-Instruct checkpoint on Apple M5, the full database schema, greedy decoding and up to 256 generated tokens. The original has no adapter. The pilot used 500 examples at a 1,024-token limit. The full adapter used 5,967 examples at 3,072 tokens. Both data coverage and training length changed.</p>
<p>Assisted generation checks identifiers and joins, looks up capitalization of text values and retries unresolved identifiers once. It receives no reference SQL. Column order and duplicate rows matter. Row order matters when the reference has an outer ORDER BY. All failures stay in the denominator. A match on one database can still conceal a logic error.</p>
<p>Every query was scored again from the saved SQL. The official Spider development set remains reserved. These are internal execution results.</p>
<h2>Inspect individual questions</h2>
<p>Each model shows raw → assisted. “Diff” means SQLite ran the query but returned a different result. Open a question to compare its SQL.</p>
<div class="tools"><label>Search<input id="search" type="search" placeholder="Question or ID"></label><label>Database<select id="database"><option value="">All databases</option>"""
        + options
        + """</select></label>
<label>Show<select id="subset"><option value="">All questions</option><option value="other">Outside earlier reviews</option>
<option value="raw-won">Full gained vs pilot · raw</option><option value="raw-lost">Full lost vs pilot · raw</option>
<option value="assisted-won">Full gained vs pilot · assisted</option><option value="assisted-lost">Full lost vs pilot · assisted</option>
<option value="fixed">Full recovered with repair</option><option value="miss">Full still missed after repair</option></select></label></div>
<p id="count" aria-live="polite">1,030 questions</p>"""
        + cases
        + FOOTER
    )


HEADER = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Text to SQL | Stage 15 | Three Qwen models</title>
<style>
*{box-sizing:border-box}body{background:#f8f9f6;color:#173338;font:16px/1.5 -apple-system,BlinkMacSystemFont,Arial,sans-serif;margin:0}
main{width:min(1050px,94%);margin:32px auto 100px;border-top:5px solid #097565}h1,h2,h3{line-height:1.15;letter-spacing:-.025em}
h1{font-size:clamp(30px,4vw,46px);margin:15px 0}h2{margin-top:42px}h3{margin:27px 0 12px}
p{max-width:88ch}header,small,.label,#count{font-weight:600;font-size:14px;color:#516569}header{margin-top:18px;letter-spacing:.06em}
section,.badges,.tools{display:flex;flex-wrap:wrap;gap:12px}section{margin:24px 0}
section div{flex:1 1 285px;padding:20px;background:#e2f1ed;border-radius:12px}section strong{font-size:28px;color:#006958}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
th,td{text-align:right;border-bottom:1px solid #cfdbd9;white-space:nowrap;padding:11px 9px}
th{background:#e8eeec}th:first-child,td:first-child{text-align:left}td span{color:#516569}
details{background:#fff;padding:14px 17px;border:1px solid #d6e3df;border-radius:9px;margin:7px 0}summary{cursor:pointer}
summary small{margin-right:10px}.badges{font-size:13px;margin:6px 0 0 17px;color:#4c6365}.match{color:#00735c}.diff{color:#945018}.error{color:#a23124}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f5f4;padding:13px;font:14px/1.55 Menlo,monospace;margin:4px 0 14px}
.label{margin-bottom:4px}label{flex:1 1 225px;font-size:14px;font-weight:600}select,input{width:100%;font:inherit;font-weight:400;color:inherit;background:white;border:1px solid #adbfbc;border-radius:6px;padding:10px;margin-top:3px}
@media print{.case,.tools,#count{display:none}.scroll{overflow:visible}table{font-size:10px}th,td{padding:4px}h2,h3{break-after:avoid}}
</style><main><header>TEXT TO SQL &nbsp; / &nbsp; STAGE 15 &nbsp; / &nbsp; INTERNAL VALIDATION</header>
<h1>Three models, the same 1,030 questions</h1><p>21 held-out databases &nbsp;·&nbsp; 3,090 first attempts &nbsp;·&nbsp; 6,180 scored outputs</p><section>"""
FOOTER = """</main><script>
const controls=['search','database','subset'].map(id=>document.getElementById(id));
const cases=[...document.querySelectorAll('.case')].map(el=>[el,el.querySelector('summary').textContent.toLowerCase()]);
function filterCases(){
 const [q,db,tag]=controls.map(el=>el.value.trim().toLowerCase());
 let count=0;
 for(const [el,title] of cases){
  el.hidden=!(title.includes(q)&&(!db||el.dataset.db.toLowerCase()===db)&&(!tag||el.dataset.tags.split(' ').includes(tag)));
  if(!el.hidden)count++;
 }
 document.getElementById('count').textContent=count.toLocaleString()+(count===1?' question':' questions');
}
controls.forEach(el=>el.addEventListener('input',filterCases));filterCases();
</script></html>"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    folder = parser.parse_args().directory
    (folder / "review.html").write_text(build(folder), encoding="utf-8")
