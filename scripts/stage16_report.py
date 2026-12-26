"""Produce the offline, searchable Stage 16 review from verified local reports."""

import argparse
from html import escape
from pathlib import Path

from scripts.stage15_compare import read, require
from scripts.stage15_report import FOOTER, HEADER, LABEL, MODE, sql_block, table
from scripts.stage16_compare import DEFAULT, KEYS
from text2sql.data import digest

ORDER = ("full", "pilot")
CATEGORIES = {
    "full_only": "Only the full model matched",
    "pilot_only": "Only the pilot matched",
    "both": "Both matched",
    "neither": "Neither matched",
    "reference_error": "Reference failed",
    "full_fixed": "Repair recovered a full-model answer",
    "pilot_fixed": "Repair recovered a pilot answer",
    "full_lost": "Full model lost a match after repair",
    "pilot_lost": "Pilot lost a match after repair",
}


def percent(score):
    return f"{100 * score['accuracy']:.2f}%"


def results(cohort):
    body = []
    for model in ORDER:
        direct = cohort["scores"][model + "-raw"]
        repaired = cohort["scores"][model + "-assisted"]
        diff = cohort["pairs"][f"{model}-assisted_vs_{model}-raw"]
        body.append(
            [
                LABEL[model],
                f"<strong>{percent(repaired)}</strong> ({repaired['correct']:,}/{cohort['count']:,})",
                f"{percent(direct)} ({direct['correct']:,}/{cohort['count']:,})",
                diff["gains"],
                diff["regressions"],
                f"{diff['delta_pp']:+.2f}",
            ]
        )
    return table(
        [
            "Adapter · examples",
            "With repairs",
            "Raw SQL",
            "Recovered",
            "Lost",
            "Repair Δ (points)",
        ],
        body,
    )


def pair_table(summary, verification):
    body = []
    for mode in ("assisted", "raw"):
        counts = verification[mode]
        pair = summary["pairs"][f"full-{mode}_vs_pilot-{mode}"]
        lo, hi = pair["ci95_pp"]
        body.append(
            [
                MODE[mode],
                *[
                    len(counts[k])
                    for k in ("both", "full_only", "pilot_only", "neither")
                ],
                f"{pair['delta_pp']:+.2f}",
                f"{lo:+.2f} to {hi:+.2f}",
            ]
        )
    return table(
        [
            "Mode",
            "Both",
            "Full only",
            "Pilot only",
            "Neither",
            "Full − pilot (points)",
            "95% interval",
        ],
        body,
    )


def error_table(summary):
    body = []
    for model in ORDER:
        for mode in ("assisted", "raw"):
            s = summary["scores"][model + "-" + mode]
            body.append(
                [
                    LABEL[model],
                    MODE[mode],
                    s["correct"],
                    s["executable_wrong"],
                    s["prediction_errors"],
                    s["gold_errors"],
                ]
            )
    return table(
        [
            "Adapter",
            "Mode",
            "Match",
            "Wrong result",
            "Query failed",
            "Reference failed",
        ],
        body,
    )


def per_database(summary):
    body = []
    for db, g in summary["by_database"].items():
        s = g["scores"]
        pair = g["pairs"]["full-assisted_vs_pilot-assisted"]
        body.append(
            [
                escape(db),
                g["count"],
                percent(s["full-assisted"]),
                percent(s["pilot-assisted"]),
                f"{pair['net']:+d}",
                percent(s["full-raw"]),
                percent(s["pilot-raw"]),
            ]
        )
    return table(
        [
            "Database",
            "Questions",
            "Full + repair",
            "Pilot + repair",
            "Net full matches",
            "Raw full",
            "Raw pilot",
        ],
        body,
    )


def badge(d):
    if d["status"] == "gold_error":
        return '<b class="error">reference failed</b>'
    if d["status"] == "prediction_error":
        return '<b class="error">error</b>'
    if d["correct"]:
        return '<b class="match">match</b>'
    return '<b class="diff">different</b>'


def case(rows, category):
    ref = rows["full-assisted"]
    content = []
    badges = []
    tags = [category]
    for m in ORDER:
        raw = rows[m + "-raw"]
        assisted = rows[m + "-assisted"]
        if raw["correct"] != assisted["correct"]:
            tags.append(m + ("_fixed" if assisted["correct"] else "_lost"))
        badges.append(
            f"<span>{m.title()} &nbsp; {badge(raw)} → {badge(assisted)}</span>"
        )
        source = sql_block(LABEL[m] + " · raw", raw["predicted_sql"])
        if raw["status"] == "prediction_error":
            source += f'<p class="error">{escape(raw["error"])}</p>'
        if raw["predicted_sql"] != assisted["predicted_sql"]:
            source += sql_block(
                "After " + ", ".join(assisted["actions"]), assisted["predicted_sql"]
            )
            if assisted["status"] == "prediction_error":
                source += f'<p class="error">{escape(assisted["error"])}</p>'
        else:
            source += '<p class="label">SQL unchanged after checks</p>'
        content.append("<div>" + source + "</div>")
    error = (
        f'<p class="error">{escape(ref["error"])}. Both models matched in the larger replay.</p>'
        if category == "reference_error"
        else ""
    )
    db = escape(ref["db_id"])
    return (
        f'<details class="case" data-tags="{" ".join(tags)}" data-db="{db}">'
        f"<summary><small>#{ref['id']} · {db}</small>{escape(ref['question'])}"
        f'<div class="badges">{"".join(badges)}</div></summary>'
        + sql_block("Reference SQL", ref["gold_sql"])
        + error
        + f'<div class="sqlpair">{"".join(content)}</div></details>'
    )


def limit_note(folder, verification):
    secondary = read(folder / "row-limit-check.json")
    require(
        secondary["primary_comparison_sha256"] == verification["comparison_sha256"],
        "Changed secondary report",
    )
    rows = secondary["affected"]
    require(
        {r["id"] for r in rows} == set(verification["assisted"]["reference_error"])
        and all(
            r["identical_to_reference_sql"]
            and all(v["correct"] for v in r["outcomes"].values())
            for r in rows
        ),
        "Review the large-result cases before publication",
    )
    ids = ", ".join("#" + str(r["id"]) for r in rows)
    counts = ", ".join(f"{n:,}" for n in sorted({r["reference_rows"] for r in rows}))
    return (
        f"<h3>Checking large results</h3><p>The Stage 15 limit of 10,000 rows blocked the reference results for {ids}. Each returned {counts} rows. Both adapters generated the exact reference SQL. The primary scores above retain the frozen rule, counting these two as misses for both.</p>"
        f"<p>A separate replay used a {secondary['max_rows']:,}-row ceiling and reversible decoding for malformed UTF-8 text on every query. The table below shows that replay. Both questions matched for both models. No other outcome changed. The remaining sections use the original scoring rules.</p>"
        + results(secondary["cohorts"]["all"])
    )


def build(folder):
    data = read(folder / "comparison.json")
    verification = read(folder / "verification.json")
    require(
        verification["unchanged_on_replay"]
        and verification["comparison_sha256"] == digest(folder / "comparison.json")
        and verification["protocol_sha256"] == digest(folder / "protocol.json"),
        "Unverified comparison",
    )
    reports = {}
    for key in KEYS:
        path = folder / f"{key}.json"
        require(digest(path) == data["report_sha256"][key], "Results changed")
        reports[key] = read(path)["details"]
    group = data["cohorts"]["all"]
    pair = group["pairs"]["full-assisted_vs_pilot-assisted"]
    lo, hi = pair["ci95_pp"]
    n = group["count"]
    classes = {i: c for c, ids in verification["assisted"].items() for i in ids}
    require(
        sorted(classes) == sorted(group["sample_ids"]), "Incomplete paired outcomes"
    )
    cards = "".join(
        f"<div><small>{LABEL[m]} training examples · repairs on</small><br>"
        f"<strong>{percent(group['scores'][m + '-assisted'])}</strong> &nbsp; {group['scores'][m + '-assisted']['correct']:,} / {n:,} matched</div>"
        for m in ORDER
    )
    by_db = [
        g["pairs"]["full-assisted_vs_pilot-assisted"]["net"]
        for g in group["by_database"].values()
    ]
    lead = f"The full model led on {sum(v > 0 for v in by_db)} databases, the pilot led on {sum(v < 0 for v in by_db)}, and {by_db.count(0)} tied."
    if lo <= 0 <= hi:
        lead += " The uncertainty interval includes zero, so this result leaves the ranking across databases uncertain."
    extra = ""
    if data["reference_errors"]:
        extra = limit_note(folder, verification)
    cases = "".join(
        case(dict(zip(KEYS, records, strict=True)), classes[records[0]["id"]])
        for records in zip(*(reports[k] for k in KEYS), strict=True)
    )
    db_options = "".join(
        f"<option>{escape(db)}</option>" for db in group["by_database"]
    )
    tag_options = "".join(
        f'<option value="{k}">{escape(label)}</option>'
        for k, label in CATEGORIES.items()
        if k != "reference_error" or data["reference_errors"]
    )
    style = HEADER.split("<style>", 1)[1].split("</style>", 1)[0]
    return (
        f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Stage 16 | Spider development set | Full and pilot LoRA</title>
<style>{style}
.sqlpair{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}
@media(max-width:720px){{.sqlpair{{display:block}}}}.sqlpair p{{overflow-wrap:anywhere}}
section div:first-child{{background:#dcedf4}}section div:first-child strong{{color:#164e66}}
</style><main><header>TEXT TO SQL &nbsp; / &nbsp; STAGE 16 &nbsp; / &nbsp; 17 DEC 2026</header>
<h1>Full and pilot LoRA on Spider dev</h1>
<p>{n:,} questions on {group["databases"]} held-out databases · Qwen2.5-Coder-1.5B-Instruct · 8-bit MLX on Apple M5</p>
<section>{cards}</section>
<p><strong>With repairs, the full model scored {pair["delta_pp"]:+.2f} percentage points relative to the pilot ({pair["net"]:+d} matches).</strong> {lead}</p>
<p>The dataset is the official Spider development split. The metric is local execution agreement on its supplied SQLite databases. No official test-suite or leaderboard scoring was performed.</p>
<h2>What the SQL repairs changed</h2>
{results(group)}
<p>Both models used the same checks for names, joins and stored capitalization, with at most one retry on unresolved identifiers. Recovered and lost answers compare each model with its own first attempt.</p>
{extra}
<h2>Which questions did the models agree on?</h2>
{pair_table(group, verification)}
<p>“Both” means both models returned the reference result. “Neither” means both missed. These counts omit the two blocked references. The 95% intervals use 5,000 paired bootstrap samples of whole databases, keeping related questions together. The differences are in percentage points.</p>
<h2>What went wrong?</h2>
{error_table(group)}
<p>Wrong results are executable queries whose output differed from the reference. A failed query includes any generation or execution failure. Reference failures are counted separately.</p>
<h2>All {group["databases"]} databases</h2>
{per_database(group)}
<p>Net full matches equal the full model’s repaired matches minus the pilot’s. Overall accuracy weights each question equally.</p>
<details class="panel"><summary>Evaluation protocol and limitations</summary>
<p>Both adapters used the same base revision, full schema, prompt, greedy decoding and 256-token generation budget. All predictions were collected before scoring. The pilot trained on 500 examples with a 1,024-token limit. The full adapter trained on 5,967 examples with a 3,072-token limit. Both training coverage and sequence length changed.</p>
<p>Each predicted query and its reference run against the same read-only SQLite database. Column order and duplicate counts matter. Row order matters for an outer ORDER BY in the reference. Queries with different logic sometimes return the same rows on one database.</p>
<p>All {sum(verification["replayed"].values()):,} outcomes reproduced from the saved predictions. The comparison used the official dev file in its original order. The 20 databases are disjoint from training and internal validation. Some question wording can recur across different databases.</p></details>
<h2>Inspect a question</h2>
<p>Each badge shows the raw result → result after repairs. Select a question to compare SQL. IDs start at zero in the original dev file.</p>
<div class="tools"><label>Search<input id="search" type="search" placeholder="Question or ID"></label><label>Database<select id="database"><option value="">All databases</option>{db_options}</select></label><label>Result with repairs<select id="subset"><option value="">All questions</option>{tag_options}</select></label></div>
<p id="count" aria-live="polite">{n:,} questions</p>{cases}"""
        + FOOTER
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=DEFAULT)
    folder = parser.parse_args().directory
    (folder / "review.html").write_text(build(folder), encoding="utf-8")
