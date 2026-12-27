"""Create training questions about the jobs table, plus some general ones from Spider.

Run: .venv-v1/bin/python training/make_data.py
"""

import json
import random
import re
import sqlite3
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import final_questions
import new_questions
from test_questions import TESTS

ROOT = Path(__file__).resolve().parent.parent
DATABASE = ROOT / "data/jobs/jobs.db"
SPIDER = ROOT / "data/processed"
OUTPUT = ROOT / "data/lora"
JOBS_TRAIN, JOBS_VALID, SPIDER_VALID = 1300, 40, 40

R = random.Random(7)
MID = "(salary_min + salary_max) / 2.0"
COUNTRIES = "India,USA,UK,Germany,France,Japan,China,Brazil,Canada,Mexico,Spain,Italy,Portugal,Nepal,Kenya,Egypt,Norway,Sweden,Poland,Turkey,Vietnam,Thailand,Singapore,Malaysia,Indonesia,Pakistan,Bangladesh,Sri Lanka,South Africa,Nigeria,Ghana,Chile,Peru,Colombia,Argentina,New Zealand,Australia,Ireland,Greece,Austria,Belgium,Finland,Denmark,Iceland,South Korea,Saudi Arabia,UAE,Qatar,Israel,Russia".split(",")
CITIES = "London,Tokyo,Paris,Berlin,Cairo,Dublin,Rome,Madrid,Beijing,Ottawa,Lisbon,Vienna,Oslo,Nairobi,Bangkok,Doha,Lima,Athens".split(",")
TITLES = "Data Scientist,Data Analyst,Data Engineer,Software Engineer,Web Developer,Java Developer,Business Analyst,Product Manager,Project Manager,Accountant,Teacher,Architect,Civil Engineer,Mechanical Engineer,Network Engineer,Financial Analyst,Graphic Designer,HR Manager,Marketing Manager,Sales Manager,Content Writer,Social Worker,Psychologist,Veterinarian,UX Researcher,QA Engineer,Systems Analyst,Paralegal,Event Planner,Urban Planner,Database Administrator,Investment Banker,Registered Nurse,Technical Writer,Software Tester,Legal Advisor".split(",")
SECTORS = "Financial Services,Energy,Retail,Insurance,Technology,Healthcare,Automotive,Real Estate,Manufacturing,Telecommunications,Utilities,Banking,Pharmaceuticals,Transportation,Consumer Goods,Chemicals,Entertainment,Mining,Construction,Hospitality,Airlines,E-commerce".split(",")
PORTALS = "CareerBuilder,Dice,FlexJobs,Glassdoor,Idealist,Indeed,Internships.com,Jobs2Careers,LinkedIn,Monster,SimplyHired,Snagajob,Stack Overflow Jobs,The Muse,USAJOBS,ZipRecruiter".split(",")
QUALIFICATIONS = "BA,BBA,BCA,B.Com,B.Tech,M.Com,M.Tech,MBA,MCA,PhD".split(",")
STATES = "California,New York,Illinois,Maharashtra,Ohio,Florida,Virginia,England,Georgia,Michigan,New South Wales,Pennsylvania".split(",")
SKILLS = "Python,SQL,Excel,Java,JavaScript,communication,leadership,project management,statistical analysis,negotiation,budgeting,SEO,AutoCAD,data visualization,problem-solving".split(",")
BENEFITS = "Health Insurance,Parental Leave,Relocation Assistance,Childcare Assistance,Profit-Sharing,Wellness Programs,Retirement Plans,Financial Counseling,Legal Assistance,Employee Discounts,Professional Development".split(",")
WORK = {"Intern": "internship", "Temporary": "temporary", "Full-Time": "full-time", "Contract": "contract", "Part-Time": "part-time"}
MONTHS = "January,February,March,April,May,June,July,August,September,October,November,December".split(",")

# column: (one, many)
GROUPS = {
    "country": ("country", "countries"),
    "city": ("city", "cities"),
    "job_title": ("job title", "job titles"),
    "company": ("company", "companies"),
    "sector": ("sector", "sectors"),
    "industry": ("industry", "industries"),
    "work_type": ("work type", "work types"),
    "qualification": ("qualification", "qualifications"),
    "job_portal": ("job portal", "job portals"),
    "role": ("role", "roles"),
}
BIG = ["country", "city", "job_title", "company", "sector", "industry", "role"]
SMALL = ["work_type", "qualification", "job_portal", "sector", "country"]


def quoted(text):
    return "'" + text.replace("'", "''") + "'"


def a_month():
    year, month = R.choice([(2021, R.randint(10, 12)), (2022, R.randint(1, 12)), (2023, R.randint(1, 8))])
    return f"{MONTHS[month - 1]} {year}", f"{year}-{month:02d}"


def condition(kind):
    """Return (words, SQL, where the words go)."""
    if kind == "country":
        x = R.choice(COUNTRIES)
        return f"in {x}", f"country = {quoted(x)}", "after"
    if kind == "countries":
        x, y = R.sample(COUNTRIES, 2)
        return R.choice([f"in {x} or {y}", f"in either {x} or {y}"]), f"country IN ({quoted(x)}, {quoted(y)})", "after"
    if kind == "not_country":
        x = R.choice(COUNTRIES)
        return R.choice([f"outside {x}", f"not in {x}"]), f"country != {quoted(x)}", "after"
    if kind == "city":
        x = R.choice(CITIES)
        return f"in {x}", f"city = {quoted(x)}", "after"
    if kind == "title":
        x = R.choice(TITLES)
        return x, f"job_title = {quoted(x)}", "title"
    if kind == "work":
        x = R.choice(list(WORK))
        return WORK[x], f"work_type = {quoted(x)}", "work"
    if kind == "qualification":
        x = R.choice(QUALIFICATIONS)
        return R.choice([f"that need a {x}", f"asking for a {x}", f"for {x} holders"]), f"qualification = {quoted(x)}", "after"
    if kind == "gender":
        words, x = R.choice([("for men only", "Male"), ("only for women", "Female"), ("open to both genders", "Both"), ("with a female preference", "Female"), ("with a male preference", "Male")])
        return words, f"gender_preference = '{x}'", "after"
    if kind == "sector":
        x = R.choice(SECTORS)
        return f"in the {x} sector", f"sector = {quoted(x)}", "after"
    if kind == "portal":
        x = R.choice(PORTALS)
        return R.choice([f"on {x}", f"listed on {x}"]), f"job_portal = {quoted(x)}", "after"
    if kind == "skill":
        x = R.choice(SKILLS)
        return R.choice([f"that mention {x} in the skills", f"needing {x} skills"]), f"skills LIKE '%{x}%'", "after"
    if kind == "benefit":
        x = R.choice(BENEFITS)
        return R.choice([f"that offer {x.lower()}", f"with {x.lower()} as a benefit"]), f"benefits LIKE '%{x}%'", "after"
    if kind == "experience":
        n = R.randint(0, 14)
        return R.choice([f"suitable for someone with {n} years of experience", f"that accept {n} years of experience"]), f"min_experience <= {n} AND max_experience >= {n}", "after"
    if kind == "fresher":
        return R.choice(["that need no experience", "for freshers"]), "min_experience = 0", "after"
    if kind == "pay":
        n = R.randrange(56, 65) * 1000
        m = R.randrange(85, 128) * 1000
        return R.choice([
            (f"with a minimum salary of at least {n}", f"salary_min >= {n}"),
            (f"with a maximum salary above {m}", f"salary_max > {m}"),
            (f"paying up to {m} or more", f"salary_max >= {m}"),
        ]) + ("after",)
    if kind == "year":
        x = R.choice([2021, 2022, 2023])
        return R.choice([f"posted in {x}", f"from {x}"]), f"posting_date LIKE '{x}%'", "after"
    if kind == "month":
        words, x = a_month()
        return f"posted in {words}", f"posting_date LIKE '{x}%'", "after"
    if kind == "between":
        year, a = R.choice([2022, 2022, 2023]), R.randint(1, 5)
        b = a + R.randint(1, 3)
        return f"posted from {MONTHS[a - 1]} to {MONTHS[b - 1]} {year}", f"posting_date >= '{year}-{a:02d}-01' AND posting_date < '{year}-{b + 1:02d}-01'", "after"
    if kind == "state":
        x = R.choice(STATES)
        return f"at companies with a head office in {x}", f"company_state = {quoted(x)}", "after"
    if kind == "size":
        n = R.randrange(2, 13) * 10000
        return f"at companies with more than {n} employees", f"company_size > {n}", "after"
    raise ValueError(kind)


KINDS = ["country"] * 4 + ["title"] * 3 + ["work"] * 3 + ["qualification", "gender", "sector", "portal", "skill", "benefit", "experience", "year"] * 2 + ["countries", "not_country", "city", "fresher", "pay", "month", "between", "state", "size"]
CLASH = [{"country", "countries", "not_country", "city"}, {"year", "month", "between"}, {"experience", "fresher"}]


def jobs(low, high, avoid=()):
    """Return a phrase such as 'full-time Teacher jobs in India' and its conditions."""
    chosen, wanted = [], R.randint(low, high)
    while len(chosen) < wanted:
        kind = R.choice(KINDS)
        if kind in chosen or kind in avoid or any(kind in c and c & set(chosen) for c in CLASH):
            continue
        chosen.append(kind)
    parts = {k: condition(k) for k in chosen}
    work = parts["work"][0] if "work" in parts else ""
    title = parts["title"][0] if "title" in parts else ""
    if work == "internship":
        noun = f"{title} internships".strip()
    else:
        noun = " ".join(x for x in (work, title, "jobs") if x)
    after = " and ".join(p[0] for p in parts.values() if p[2] == "after") if R.random() < 0.3 else " ".join(p[0] for p in parts.values() if p[2] == "after")
    return f"{noun} {after}".strip(), [p[1] for p in parts.values()]


def where(conditions, *extra):
    every = [*conditions, *extra]
    return " WHERE " + " AND ".join(every) if every else ""


def avoid_for(column):
    return {
        "country": {"country", "countries", "not_country", "city"},
        "city": {"country", "countries", "not_country", "city"},
        "job_title": {"title"}, "role": {"title"}, "sector": {"sector"}, "industry": {"sector"},
        "work_type": {"work"}, "qualification": {"qualification"}, "job_portal": {"portal"}, "company": {"state"},
    }[column]


def measure():
    """Return (words, SQL)."""
    return R.choice([
        ("average salary", f"AVG({MID})"), ("average salary", f"AVG({MID})"),
        ("average maximum salary", "AVG(salary_max)"), ("average minimum salary", "AVG(salary_min)"),
        ("highest maximum salary", "MAX(salary_max)"), ("lowest minimum salary", "MIN(salary_min)"),
        ("average company size", "AVG(company_size)"), ("average minimum experience", "AVG(min_experience)"),
    ])


# ---------- one table, no grouping ----------
def f_list():
    phrase, c = jobs(1, 3)
    words, columns = R.choice([("job title and company", "job_title, company"), ("company and city", "company, city"), ("role, company and maximum salary", "role, company, salary_max"), ("job title, minimum salary and maximum salary", "job_title, salary_min, salary_max"), ("contact person and phone number", "contact_person, contact_phone")])
    return R.choice([f"Show the {words} of {phrase}", f"List the {words} for all {phrase}", f"Give me the {words} for {phrase}"]), f"SELECT {columns} FROM jobs{where(c)}"


def f_all():
    phrase, c = jobs(1, 2)
    return R.choice([f"Show all {phrase}", f"Get every detail of {phrase}", f"Find {phrase}"]), f"SELECT * FROM jobs{where(c)}"


def f_count():
    phrase, c = jobs(1, 4)
    return R.choice([f"How many {phrase} are there?", f"Count the {phrase}", f"What is the number of {phrase}?", f"Tell me how many {phrase} we have"]), f"SELECT COUNT(*) FROM jobs{where(c)}"


def f_distinct():
    g = R.choice(BIG)
    phrase, c = jobs(1, 2, avoid_for(g))
    many = GROUPS[g][1]
    if R.random() < 0.5:
        return R.choice([f"How many different {many} have {phrase}?", f"Count the unique {many} with {phrase}"]), f"SELECT COUNT(DISTINCT {g}) FROM jobs{where(c)}"
    return R.choice([f"Which {many} have {phrase}?", f"List the unique {many} that have {phrase}"]), f"SELECT DISTINCT {g} FROM jobs{where(c)}"


def f_measure():
    phrase, c = jobs(1, 3)
    words, sql = measure()
    return R.choice([f"What is the {words} of {phrase}?", f"Find the {words} for {phrase}"]), f"SELECT {sql} FROM jobs{where(c)}"


def f_dates():
    phrase, c = jobs(1, 2, {"year", "month", "between"})
    words, sql = R.choice([("first", "MIN"), ("most recent", "MAX"), ("latest", "MAX"), ("earliest", "MIN")])
    return f"When was the {words} posting among {phrase}?", f"SELECT {sql}(posting_date) FROM jobs{where(c)}"


def f_percent():
    phrase, c = jobs(0, 1)
    words, x, place = condition(R.choice(["work", "qualification", "gender", "skill", "benefit", "country", "fresher"]))
    if any(x.split()[0] == y.split()[0] for y in c):
        return None
    words = f"are {words}s" if words == "internship" else f"are {words}" if place == "work" else f"are {words}" if words.startswith(("in ", "for ", "open", "only")) else f"are ones {words}"
    base = "all jobs" if phrase == "jobs" else phrase
    return R.choice([f"What percentage of {base} {words}?", f"Out of {base}, what percent {words}?"]), f"SELECT 100.0 * SUM({x}) / COUNT(*) FROM jobs{where(c)}" if " AND " not in x else None


def f_difference():
    kind = R.choice(["country", "title", "qualification", "portal", "sector"])
    column = {"title": "job_title", "portal": "job_portal"}.get(kind, kind)
    pool = {"country": COUNTRIES, "title": TITLES, "qualification": QUALIFICATIONS, "portal": PORTALS, "sector": SECTORS}[kind]
    x, y = R.sample(pool, 2)
    phrase, c = jobs(0, 1, avoid_for(column))
    question = {"country": f"How many more {phrase} are there in {x} than in {y}?", "title": f"What is the difference between the number of {x} and {y} listings?", "qualification": f"How many more jobs ask for {x} than {y}?", "portal": f"How many more jobs does {x} have than {y}?", "sector": f"What is the gap in job count between the {x} sector and the {y} sector?"}[kind]
    if kind != "country":
        c = []
    return question, f"SELECT SUM({column} = {quoted(x)}) - SUM({column} = {quoted(y)}) FROM jobs{where(c)}"


def f_month_change():
    (w1, m1), (w2, m2) = sorted([a_month(), a_month()], key=lambda x: x[1])
    if m1 == m2:
        return None
    return R.choice([f"How did the number of postings change between {w1} and {w2}?", f"What is the change in job postings from {w1} to {w2}?"]), f"SELECT SUM(posting_date LIKE '{m2}%') - SUM(posting_date LIKE '{m1}%') FROM jobs"


# ---------- grouping ----------
def f_group_count():
    g = R.choice(SMALL + ["job_title"])
    phrase, c = jobs(0, 2, avoid_for(g))
    one = GROUPS[g][0]
    return R.choice([f"How many {phrase} are there in each {one}?" if g in ("country", "sector") else f"How many {phrase} are there for each {one}?", f"Count {phrase} by {one}", f"Show the number of {phrase} per {one}"]), f"SELECT {g}, COUNT(*) FROM jobs{where(c)} GROUP BY {g}"


def f_group_measure():
    g = R.choice(SMALL + ["job_title"])
    phrase, c = jobs(0, 2, avoid_for(g))
    words, sql = measure()
    one = GROUPS[g][0]
    return R.choice([f"What is the {words} of {phrase} for each {one}?", f"Show the {words} by {one} for {phrase}"]), f"SELECT {g}, {sql} FROM jobs{where(c)} GROUP BY {g}"


def f_top_count():
    g, n = R.choice(BIG + ["job_portal"]), R.choice([1, 1, 3, 5, 10])
    phrase, c = jobs(0, 2, avoid_for(g))
    one, many = GROUPS[g]
    word, order = R.choice([("most", " DESC"), ("most", " DESC"), ("fewest", "")])
    question = f"Which {one} has the {word} {phrase}?" if n == 1 else R.choice([f"Which {n} {many} have the {word} {phrase}?", f"List the {n} {many} with the {word} {phrase}"])
    return question, f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} ORDER BY COUNT(*){order} LIMIT {n}"


def f_top_measure():
    g, n = R.choice(BIG), R.choice([1, 1, 3, 5])
    phrase, c = jobs(0, 1, avoid_for(g))
    one, many = GROUPS[g]
    words, sql = R.choice([("average salary", f"AVG({MID})"), ("average maximum salary", "AVG(salary_max)"), ("average company size", "AVG(company_size)")])
    word, order = R.choice([("highest", " DESC"), ("highest", " DESC"), ("lowest", "")])
    tail = "" if phrase == "jobs" else f" for {phrase}"
    question = R.choice([f"Which {one} has the {word} {words}{tail}?", f"What is the {one} with the {word} {words}{tail}?"]) if n == 1 else f"Name the {n} {many} with the {word} {words}{tail}"
    return question, f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} ORDER BY {sql}{order} LIMIT {n}"


def f_nth():
    g, n = R.choice(BIG), R.randint(2, 5)
    phrase, c = jobs(0, 1, avoid_for(g))
    one = GROUPS[g][0]
    nth = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}[n]
    if R.random() < 0.5:
        return R.choice([f"Which {one} has the {nth} most {phrase}?", f"What is the {nth} most common {one} among {phrase}?"]), f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} ORDER BY COUNT(*) DESC LIMIT 1 OFFSET {n - 1}"
    return R.choice([f"Which {one} has the {nth} highest average salary for {phrase}?", f"Find the {nth} best paying {one} on average for {phrase}"]), f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} ORDER BY AVG({MID}) DESC LIMIT 1 OFFSET {n - 1}"


def f_having():
    g = R.choice(BIG)
    phrase, c = jobs(0, 1, avoid_for(g))
    many = GROUPS[g][1]
    n = R.choice([50, 100, 200, 500, 1000, 1800, 5000, 7400, 10000])
    word, sign = R.choice([("more than", ">"), ("at least", ">="), ("fewer than", "<"), ("less than", "<")])
    inner = f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} HAVING COUNT(*) {sign} {n}"
    if R.random() < 0.5:
        return R.choice([f"How many {many} have {word} {n} {phrase}?", f"Count the {many} with {word} {n} {phrase}"]), f"SELECT COUNT(*) FROM ({inner})"
    return f"Which {many} have {word} {n} {phrase}?", inner


def f_most_distinct():
    g, h = R.choice([("sector", "company"), ("industry", "company"), ("company_state", "company"), ("job_title", "role"), ("company", "country"), ("country", "company"), ("sector", "industry")])
    phrase, c = jobs(1, 2, {"country", "countries", "not_country", "city", "title", "sector", "state"}) if g in ("company", "country") else ("jobs", [])
    one = "head office state" if g == "company_state" else GROUPS[g][0]
    if g == "company_state":
        c = ["company_state != 'Unknown'"]
    note = ", leaving out unknown values" if g == "company_state" else ""
    tail = "" if phrase == "jobs" else f" with {phrase}"
    return R.choice([f"Which {one} has the most different {GROUPS[h][1]}{tail}{note}?", f"Which {one} has the largest number of {GROUPS[h][1]}{tail}{note}?"]), f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} ORDER BY COUNT(DISTINCT {h}) DESC LIMIT 1"


def f_known():
    column, words = R.choice([("company_ceo", "CEO"), ("company_ticker", "ticker"), ("company_state", "head office state"), ("company_website", "company website"), ("company_city", "head office city")])
    if R.random() < 0.4:
        negative = R.random() < 0.5
        return f"How many jobs have {'a known' if negative else 'an unknown'} {words}?", f"SELECT COUNT(*) FROM jobs WHERE {column} {'!=' if negative else '='} 'Unknown'"
    n = R.choice([1, 3, 5])
    return f"Which {n if n > 1 else ''} {words}{'s have' if n > 1 else ' has'} the most jobs, excluding unknown ones?".replace("  ", " "), f"SELECT {column} FROM jobs WHERE {column} != 'Unknown' GROUP BY {column} ORDER BY COUNT(*) DESC LIMIT {n}"


def f_per_time():
    phrase, c = jobs(0, 2, {"year", "month", "between"})
    unit, n = R.choice([("month", 7), ("year", 4)])
    if R.random() < 0.6:
        return R.choice([f"How many {phrase} were posted each {unit}?", f"Show the number of {phrase} posted per {unit}"]), f"SELECT substr(posting_date, 1, {n}), COUNT(*) FROM jobs{where(c)} GROUP BY 1"
    word, order = R.choice([("most", " DESC"), ("fewest", "")])
    return f"Which {unit} had the {word} {phrase} posted?", f"SELECT substr(posting_date, 1, {n}) FROM jobs{where(c)} GROUP BY 1 ORDER BY COUNT(*){order} LIMIT 1"


# ---------- harder logic ----------
def f_never():
    g = R.choice(["company", "company", "country", "job_title"])
    phrase, c = jobs(2, 3, avoid_for(g))
    many = GROUPS[g][1]
    inner = f"SELECT {g} FROM jobs EXCEPT SELECT {g} FROM jobs{where(c)}"
    if R.random() < 0.6:
        return R.choice([f"How many {many} have no {phrase}?", f"How many {many} do not have any {phrase}?", f"Count the {many} without a single one of the {phrase}"]), f"SELECT COUNT(*) FROM ({inner})"
    return R.choice([f"Which {many} have no {phrase}?", f"List {many} that never posted {phrase}"]), inner


def f_both():
    title = R.choice(TITLES)
    x, y = R.sample(COUNTRIES, 2)
    word, sql = R.choice([("both", "INTERSECT"), ("not", "EXCEPT")])
    extra = R.choice([[], [f"work_type = {quoted(w := R.choice(list(WORK)))}"]])
    kind = "" if not extra else ("internship" if w == "Intern" else WORK[w]) + " "
    thing = f"{kind}{title} jobs"
    a, b = (f"SELECT company FROM jobs WHERE job_title = {quoted(title)} AND country = {quoted(z)}" + "".join(f" AND {e}" for e in extra) for z in (x, y))
    place = f"in both {x} and {y}" if word == "both" else f"in {x} but not in {y}"
    if R.random() < 0.6:
        return R.choice([f"How many companies have {thing} {place}?", f"Count the companies offering {thing} {place}"]), f"SELECT COUNT(*) FROM ({a} {sql} {b})"
    return f"Which companies have {thing} {place}?", f"{a} {sql} {b}"


def f_above_average():
    g = R.choice(BIG)
    phrase, c = jobs(0, 1, avoid_for(g))
    many = GROUPS[g][1]
    words, sql = R.choice([("average salary", f"AVG({MID})"), ("average salary", f"AVG({MID})"), ("average maximum salary", "AVG(salary_max)"), ("average company size", "AVG(company_size)")])
    word, sign = R.choice([("above", ">"), ("higher than", ">"), ("below", "<"), ("lower than", "<")])
    inner = f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} HAVING {sql} {sign} (SELECT {sql} FROM jobs{where(c)})"
    tail = "" if phrase == "jobs" else f", looking only at {phrase}"
    if R.random() < 0.55:
        return R.choice([f"How many {many} have an {words} {word} the overall {words}{tail}?", f"Count the {many} whose {words} is {word} the overall one{tail}"]), f"SELECT COUNT(*) FROM ({inner})"
    return f"Which {many} have an {words} {word} the overall {words}{tail}?", inner


def f_compare_to_one():
    g, pool = R.choice([("country", COUNTRIES), ("sector", SECTORS), ("job_title", TITLES), ("job_portal", PORTALS)])
    x = R.choice(pool)
    many = GROUPS[g][1]
    name = f"the {x} sector" if g == "sector" else x
    if R.random() < 0.5:
        word, sign = R.choice([("more", ">"), ("fewer", "<")])
        inner, question = f"SELECT {g} FROM jobs GROUP BY {g} HAVING COUNT(*) {sign} (SELECT COUNT(*) FROM jobs WHERE {g} = {quoted(x)})", f"{many} have {word} jobs than {name}?"
    else:
        word, sign = R.choice([("higher", ">"), ("lower", "<")])
        inner, question = f"SELECT {g} FROM jobs GROUP BY {g} HAVING AVG({MID}) {sign} (SELECT AVG({MID}) FROM jobs WHERE {g} = {quoted(x)})", f"{many} have a {word} average salary than {name}?"
    if R.random() < 0.5:
        return "How many " + question, f"SELECT COUNT(*) FROM ({inner})"
    return "Which " + question, inner


def f_best_in_each():
    g = R.choice(["work_type", "qualification", "job_portal", "sector", "country"])
    h = R.choice([x for x in ("job_title", "country", "company", "sector") if x != g])
    phrase, c = jobs(0, 1, avoid_for(g) | avoid_for(h))
    one, best = GROUPS[g][0], GROUPS[h][0]
    if R.random() < 0.7:
        order, question = "COUNT(*) DESC", R.choice([f"For each {one}, which {best} has the most {phrase}?", f"What is the top {best} by number of {phrase} in every {one}?"])
    else:
        order, question = f"AVG({MID}) DESC", f"For each {one}, which {best} has the highest average salary for {phrase}?"
    return question, f"SELECT {g}, {h} FROM (SELECT {g}, {h}, ROW_NUMBER() OVER (PARTITION BY {g} ORDER BY {order}) AS r FROM jobs{where(c)} GROUP BY {g}, {h}) WHERE r = 1"


def f_average_count():
    g = R.choice(BIG)
    phrase, c = jobs(0, 2, avoid_for(g))
    one = GROUPS[g][0]
    return R.choice([f"What is the average number of {phrase} per {one}?", f"How many {phrase} does each {one} have on average?"]), f"SELECT AVG(n) FROM (SELECT COUNT(*) AS n FROM jobs{where(c)} GROUP BY {g})"


def f_percent_by_group():
    g = R.choice(["work_type", "qualification", "job_portal", "sector"])
    words, x, place = condition(R.choice(["country", "work", "gender", "qualification", "fresher"]))
    if x.startswith(g) or " AND " in x:
        return None
    words = "internships" if words == "internship" else words
    return R.choice([f"What percentage of jobs in each {GROUPS[g][0]} are {words}?", f"Show the percent of jobs {words} for every {GROUPS[g][0]}" if place == "after" else f"Show the percent of {words} jobs for every {GROUPS[g][0]}".replace("internships jobs", "internships")]), f"SELECT {g}, 100.0 * SUM({x}) / COUNT(*) FROM jobs GROUP BY {g}"


def f_two_periods():
    g = R.choice(["job_portal", "sector", "country", "job_title", "company"])
    a, b = R.sample([a_month() for _ in range(6)], 2)
    if a == b:
        return None
    inner = f"SELECT {g} FROM jobs GROUP BY {g} HAVING SUM(posting_date LIKE '{a[1]}%') > SUM(posting_date LIKE '{b[1]}%')"
    if R.random() < 0.5:
        return f"How many {GROUPS[g][1]} had more postings in {a[0]} than in {b[0]}?", f"SELECT COUNT(*) FROM ({inner})"
    return f"Which {GROUPS[g][1]} had more jobs posted in {a[0]} than in {b[0]}?", inner


def f_every_value():
    g = R.choice(["company", "job_title"])
    h, n = R.choice([("qualification", 10), ("job_portal", 16), ("gender_preference", 3), ("work_type", 5)])
    names = {"gender_preference": "gender preference"}
    phrase, c = jobs(1, 2, avoid_for(g) | (avoid_for(h) if h in GROUPS else {"gender"}))
    one = names.get(h) or GROUPS[h][0]
    inner = f"SELECT {g} FROM jobs{where(c)} GROUP BY {g} HAVING COUNT(DISTINCT {h}) = {n}"
    if R.random() < 0.6:
        return f"How many {GROUPS[g][1]} have {phrase} covering every {one}?", f"SELECT COUNT(*) FROM ({inner})"
    return f"Which {GROUPS[g][1]} have {phrase} in every {one}?", inner


def f_inside_top():
    g = R.choice(["company", "country", "job_title", "sector"])
    n = R.choice([1, 3, 5, 20])
    one, many = GROUPS[g]
    words, sql = R.choice([("average salary", f"AVG({MID})"), ("total number of jobs", "COUNT(*)"), ("average company size", "AVG(company_size)")])
    top = f"SELECT {g} FROM jobs GROUP BY {g} ORDER BY COUNT(*) DESC LIMIT {n}"
    if n == 1:
        return R.choice([f"What is the {words} in the {one} with the most listings?", f"Find the {words} for the {one} that has the most jobs"]), f"SELECT {sql} FROM jobs WHERE {g} = ({top})"
    return f"What is the {words} across the {n} {many} with the most jobs?", f"SELECT {sql} FROM jobs WHERE {g} IN ({top})"


def f_versus_group():
    g = R.choice(["country", "sector", "job_title", "company", "qualification"])
    phrase, c = jobs(0, 1, avoid_for(g))
    word, sign = R.choice([("more", ">"), ("less", "<")])
    value, words = R.choice([(MID, "salary"), ("salary_max", "maximum salary")])
    outer = " AND ".join([*c, ""]) if c else ""
    return R.choice([f"How many {phrase} have a {words} {'above' if word == 'more' else 'below'} the average {words} of their {GROUPS[g][0]}?", f"Count the {phrase} whose {words} is {word} than the average for the same {GROUPS[g][0]}"]), f"SELECT COUNT(*) FROM jobs JOIN (SELECT {g} AS g, AVG({value}) AS average FROM jobs GROUP BY {g}) ON {g} = g WHERE {outer}{value} {sign} average"


def f_running():
    phrase, c = jobs(0, 1, {"year", "month", "between"})
    word, order, sign = R.choice([("drop", "", ""), ("increase", " DESC", "")])
    return R.choice([f"In which month did {phrase} postings see the largest {word} from the previous month?", f"Which month saw the biggest month-to-month {word} in {phrase}?"]), f"SELECT month FROM (SELECT month, n - LAG(n) OVER (ORDER BY month) AS change FROM (SELECT substr(posting_date, 1, 7) AS month, COUNT(*) AS n FROM jobs{where(c)} GROUP BY 1)) WHERE change IS NOT NULL ORDER BY change{order} LIMIT 1"


# ---------- more kinds of SQL, so the model does not lean on a few patterns ----------
WORDS = ["Manager", "Analyst", "Developer", "Designer", "Specialist", "Assistant", "Consultant", "Coordinator", "Nurse", "Teacher", "Planner", "Administrator"]
DAYS = "Monday,Tuesday,Wednesday,Thursday,Friday,Saturday".split(",")


def f_contains():
    phrase, c = jobs(0, 1, {"title"})
    x = R.choice(WORDS)
    if R.random() < 0.4:
        return R.choice([f"How many {phrase} have a title without the word {x}?", f"Count {phrase} whose job title does not contain {x}"]), f"SELECT COUNT(*) FROM jobs{where(c, f"job_title NOT LIKE '%{x}%'")}"
    return R.choice([f"How many {phrase} have {x} in the title?", f"Count {phrase} whose job title includes {x}"]), f"SELECT COUNT(*) FROM jobs{where(c, f"job_title LIKE '%{x}%'")}"


def f_name_shape():
    g = R.choice(["company", "city", "country", "job_title", "sector", "industry", "role"])
    one, many = GROUPS[g]
    pick = R.random()
    if pick < 0.4:
        x = R.choice("BCDEFGHILMNOPRSTUVW")
        return R.choice([f"How many {many} begin with {x}?", f"Count the {many} whose name starts with {x}"]), f"SELECT COUNT(DISTINCT {g}) FROM jobs WHERE {g} LIKE '{x}%'"
    if pick < 0.6:
        x = R.choice(["a", "e", "s", "n", "land", "ing"])
        return f"List the {many} that end with {x}", f"SELECT DISTINCT {g} FROM jobs WHERE {g} LIKE '%{x}'"
    if pick < 0.8:
        word, order = R.choice([("longest", " DESC"), ("shortest", "")])
        n = R.choice([1, 3, 5])
        return f"Find the {f'{n} {many}' if n > 1 else one} with the {word} name{'s' * (n > 1)}", f"SELECT DISTINCT {g} FROM jobs ORDER BY LENGTH({g}){order} LIMIT {n}"
    n = R.randint(8, 25)
    return f"How many {many} have a name longer than {n} characters?", f"SELECT COUNT(DISTINCT {g}) FROM jobs WHERE LENGTH({g}) > {n}"


def f_no_skill():
    phrase, c = jobs(0, 2, {"skill", "benefit"})
    column, x = R.choice([("skills", R.choice(SKILLS)), ("benefits", R.choice(BENEFITS))])
    return R.choice([f"How many {phrase} say nothing about {x} in the {column}?", f"Count {phrase} where the {column} leave out {x}"]), f"SELECT COUNT(*) FROM jobs{where(c, f"{column} NOT LIKE '%{x}%'")}"


def f_two_words():
    phrase, c = jobs(0, 1, {"skill"})
    x, y = R.sample(SKILLS, 2)
    word, sql = R.choice([("and", "AND"), ("or", "OR")])
    test = f"skills LIKE '%{x}%' {sql} skills LIKE '%{y}%'"
    return f"How many {phrase} list {'both ' if word == 'and' else 'either '}{x} {word} {y} as skills?", f"SELECT COUNT(*) FROM jobs{where(c, f'({test})' if sql == 'OR' and c else test)}"


def f_either():
    (w1, s1, p1), (w2, s2, p2) = (condition(k) for k in R.sample(["country", "qualification", "gender", "portal", "sector"], 2))
    return R.choice([f"How many jobs are {w1} or {w2}?", f"Count jobs {w1}, or {w2}"]), f"SELECT COUNT(*) FROM jobs WHERE {s1} OR {s2}"


def f_buckets():
    column, words, low, high = R.choice([("salary_max", "maximum salary", R.randrange(85, 100) * 1000, R.randrange(105, 125) * 1000), ("min_experience", "minimum experience", R.randint(1, 2), R.randint(3, 5)), ("company_size", "company size", R.randrange(3, 6) * 10000, R.randrange(7, 12) * 10000), ("salary_min", "minimum salary", 58000, 62000)])
    a, b, d = R.choice([("low", "middle", "high"), ("small", "medium", "big"), ("A", "B", "C")])
    phrase, c = jobs(0, 1, {"pay", "experience", "fresher", "size"})
    case = f"CASE WHEN {column} < {low} THEN '{a}' WHEN {column} < {high} THEN '{b}' ELSE '{d}' END"
    if R.random() < 0.3:
        return f"How many {phrase} have a {words} below {low} and how many have {low} or more?", f"SELECT SUM({column} < {low}), SUM({column} >= {low}) FROM jobs{where(c)}"
    return R.choice([f"Split {phrase} by {words} into {a} (below {low}), {b} (from {low} up to but not including {high}) and {d} (the rest), with a count for each", f"Label {phrase} as {a} when the {words} is under {low}, {b} when it is under {high}, otherwise {d}, and count every label"]), f"SELECT {case}, COUNT(*) FROM jobs{where(c)} GROUP BY 1"


def f_weekday():
    phrase, c = jobs(0, 2, {"year", "month", "between"})
    if R.random() < 0.3:
        return R.choice([f"Count {phrase} by day of the week they were posted", f"How many {phrase} went up on each weekday?"]), f"SELECT strftime('%w', posting_date), COUNT(*) FROM jobs{where(c)} GROUP BY 1"
    i = R.randrange(6)
    return R.choice([f"How many {phrase} went up on a {DAYS[i]}?", f"Count {phrase} posted on {DAYS[i]}s"]), f"SELECT COUNT(*) FROM jobs{where(c, f"strftime('%w', posting_date) = '{i + 1}'")}"


def f_days():
    phrase, c = jobs(1, 2, {"year", "month", "between"})
    if R.random() < 0.5:
        return R.choice([f"How many days passed from the oldest to the newest posting of {phrase}?", f"Over how many days were {phrase} posted, from first to last?"]), f"SELECT julianday(MAX(posting_date)) - julianday(MIN(posting_date)) FROM jobs{where(c)}"
    n = R.choice([7, 10, 30, 60, 90])
    return f"How many {phrase} were posted in the last {n} days of the data?", f"SELECT COUNT(*) FROM jobs{where(c, f"posting_date > date((SELECT MAX(posting_date) FROM jobs), '-{n} days')")}"


def f_map():
    pick = R.random()
    if pick < 0.5:
        words, order = R.choice([("southernmost", "latitude"), ("most eastern", "longitude DESC"), ("most western", "longitude"), ("most northern", "latitude DESC")])
        g = R.choice(["country", "city"])
        return f"What is the {words} {g} in the data?", f"SELECT {g} FROM jobs ORDER BY {order} LIMIT 1"
    words, test = R.choice([("north of the equator", "latitude > 0"), ("west of the prime meridian", "longitude < 0"), ("east of the prime meridian", "longitude > 0"), (f"above latitude {(n := R.randrange(20, 60, 5))}", f"latitude > {n}")])
    return R.choice([(f"How many jobs are {words}?", f"SELECT COUNT(*) FROM jobs WHERE {test}"), (f"List the countries {words}", f"SELECT DISTINCT country FROM jobs WHERE {test}")])


def f_round():
    phrase, c = jobs(1, 2)
    words, sql = R.choice([("average salary", f"AVG({MID})"), ("average company size", "AVG(company_size)"), ("average maximum salary", "AVG(salary_max)")])
    n = R.choice([0, 1, 2])
    return f"Give the {words} of {phrase}, rounded to {'a whole number' if n == 0 else f'{n} decimal place' + 's' * (n > 1)}", f"SELECT ROUND({sql}{f', {n}' if n else ''}) FROM jobs{where(c)}"


def f_top_n_each():
    g = R.choice(["work_type", "qualification", "job_portal", "sector", "gender_preference"])
    h = R.choice([x for x in ("job_title", "country", "company", "city") if x != g])
    phrase, c = jobs(0, 1, (avoid_for(g) if g in GROUPS else {"gender"}) | avoid_for(h))
    one = "gender preference" if g == "gender_preference" else GROUPS[g][0]
    n = R.choice([2, 3, 4, 5])
    if R.random() < 0.65:
        question, test = f"Give the top {n} {GROUPS[h][1]} by number of {phrase} within each {one}", f"r <= {n}"
    else:
        question, test = f"Within each {one}, which {GROUPS[h][0]} ranks {['second', 'third'][n % 2]} by number of {phrase}?", f"r = {2 + n % 2}"
    return question, f"SELECT {g}, {h} FROM (SELECT {g}, {h}, ROW_NUMBER() OVER (PARTITION BY {g} ORDER BY COUNT(*) DESC) AS r FROM jobs{where(c)} GROUP BY {g}, {h}) WHERE {test}"


def f_cumulative():
    phrase, c = jobs(0, 2, {"year", "month", "between"})
    return R.choice([f"Give the cumulative number of {phrase} month by month", f"Month by month, how many {phrase} had been posted up to then?"]), f"SELECT month, SUM(n) OVER (ORDER BY month) FROM (SELECT substr(posting_date, 1, 7) AS month, COUNT(*) AS n FROM jobs{where(c)} GROUP BY 1)"


def f_ratio():
    kind = R.choice(["work_type", "country", "qualification", "gender_preference"])
    pool = {"work_type": list(WORK), "country": COUNTRIES, "qualification": QUALIFICATIONS, "gender_preference": ["Male", "Female"]}[kind]
    x, y = R.sample(pool, 2)
    return R.choice([f"How many times more {x} jobs than {y} jobs are there?", f"Divide the number of {x} jobs by the number of {y} jobs"]), f"SELECT 1.0 * SUM({kind} = {quoted(x)}) / SUM({kind} = {quoted(y)}) FROM jobs"


def f_two_havings():
    g, h = R.choice([("company", "country"), ("job_title", "role"), ("sector", "company"), ("industry", "company"), ("role", "sector")])
    n, m = R.choice([500, 1000, 2000, 5000]), R.randint(2, 6)
    one, many = GROUPS[g]
    test, words = R.choice([(f"COUNT(DISTINCT {h}) >= {m}", f"at least {m} different {GROUPS[h][1]}"), (f"AVG(salary_max) > {(k := R.randrange(103, 107) * 1000)}", f"an average maximum salary over {k}"), (f"AVG({MID}) > (SELECT AVG({MID}) FROM jobs)", "a better average salary than the whole table")])
    inner = f"SELECT {g} FROM jobs GROUP BY {g} HAVING COUNT(*) > {n} AND {test}"
    if R.random() < 0.6:
        return f"How many {many} have over {n} jobs and also {words}?", f"SELECT COUNT(*) FROM ({inner})"
    return f"Which {many} have over {n} jobs and also {words}?", inner


def f_spread():
    g = R.choice(["country", "sector", "job_title", "company", "qualification", "job_portal"])
    words, sql = R.choice([("number of jobs", "COUNT(*)"), ("average salary", f"AVG({MID})"), ("average maximum salary", "AVG(salary_max)")])
    phrase, c = jobs(0, 1, avoid_for(g))
    pick = R.choice([("difference between the largest and smallest", "MAX(x) - MIN(x)"), ("largest", "MAX(x)"), ("smallest", "MIN(x)")])
    return f"Work out the {words} of {phrase} for every {GROUPS[g][0]}. What is the {pick[0]} of those values?", f"SELECT {pick[1]} FROM (SELECT {sql} AS x FROM jobs{where(c)} GROUP BY {g})"


def f_top_in_both():
    g = R.choice(["company", "country", "job_title", "sector", "city"])
    n = R.choice([5, 10, 20, 50])
    kind = R.choice(["country", "work", "qualification", "portal"])
    if kind == "country" and g in ("country", "city"):
        return None
    (w1, s1, p1), (w2, s2, p2) = condition(kind), condition(kind)
    if s1 == s2:
        return None
    part = lambda t: f"SELECT {g} FROM (SELECT {g} FROM jobs WHERE {t} GROUP BY {g} ORDER BY COUNT(*) DESC LIMIT {n})"
    return f"Which {GROUPS[g][1]} are among the {n} with the most jobs both for jobs {w1} and for jobs {w2}?" if kind != "work" else f"Which {GROUPS[g][1]} are in the top {n} for both {w1} and {w2} jobs?", f"{part(s1)} INTERSECT {part(s2)}"


def f_order():
    g = R.choice(SMALL)
    word, order = R.choice([("highest to lowest", " DESC"), ("lowest to highest", "")])
    words, sql = R.choice([("average salary", f"AVG({MID})"), ("number of jobs", "COUNT(*)")])
    phrase, c = jobs(0, 1, avoid_for(g))
    return f"Sort the {GROUPS[g][1]} from {word} by {words}" + ("" if phrase == "jobs" else f" for {phrase}"), f"SELECT {g}, {sql} FROM jobs{where(c)} GROUP BY {g} ORDER BY {sql}{order}"


# ---------- everyday wording ----------
SWAPS = [
    (r"\bjobs\b", ["openings", "listings", "positions", "vacancies", "posts", "ads"]),
    (r"\bcompanies\b", ["firms", "employers", "businesses", "organisations"]),
    (r"\bcompany\b(?! size)", ["firm", "employer", "business"]),
    (r"\bcountries\b", ["nations"]), (r"\bcountry\b", ["nation"]),
    (r"\bjob titles\b", ["professions", "job names", "titles"]), (r"\bjob title\b", ["profession", "title"]),
    (r"\bjob portals\b", ["job sites", "websites"]), (r"\bjob portal\b", ["job site", "site"]),
    (r"\baverage salary\b", ["average pay", "typical pay", "mean salary", "usual pay"]),
    (r"\bqualifications\b", ["degrees"]), (r"\bqualification\b", ["degree"]),
    (r"^How many\b", ["Give me the count of", "Whats the number of", "Could you count how many", "Any idea how many"]),
    (r"^Which\b", ["Tell me which", "I want to know which", "Can you find which"]),
    (r"^What is\b", ["Whats", "Tell me", "I need"]),
]
HINDI = [
    (lambda c, w, t: f"{c} me {t} ki kitni {w} jobs hain?", lambda c, w, t: f"SELECT COUNT(*) FROM jobs WHERE country = {quoted(c)} AND work_type = {quoted(w)} AND job_title = {quoted(t)}"),
    (lambda c, w, t: f"{c} me {t} ki average salary kitni hai?", lambda c, w, t: f"SELECT AVG({MID}) FROM jobs WHERE country = {quoted(c)} AND job_title = {quoted(t)}"),
    (lambda c, w, t: f"{t} ke liye sabse zyada jobs kaunsi company deti hai?", lambda c, w, t: f"SELECT company FROM jobs WHERE job_title = {quoted(t)} GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1"),
    (lambda c, w, t: f"{c} me sabse kam {w} jobs kis sector me hain?", lambda c, w, t: f"SELECT sector FROM jobs WHERE country = {quoted(c)} AND work_type = {quoted(w)} GROUP BY sector ORDER BY COUNT(*) LIMIT 1"),
    (lambda c, w, t: f"har qualification ke liye {c} me kitni jobs hain?", lambda c, w, t: f"SELECT qualification, COUNT(*) FROM jobs WHERE country = {quoted(c)} GROUP BY qualification"),
    (lambda c, w, t: f"{t} ki sabse zyada salary kis country me milti hai average me?", lambda c, w, t: f"SELECT country FROM jobs WHERE job_title = {quoted(t)} GROUP BY country ORDER BY AVG({MID}) DESC LIMIT 1"),
]


def f_hindi():
    words, sql = R.choice(HINDI)
    c, w, t = R.choice(COUNTRIES), R.choice([x for x in WORK if x != "Intern"]), R.choice(TITLES)
    return words(c, w, t), sql(c, w, t)


def casual(question):
    """Reword a question the way people really type."""
    for pattern, options in R.sample(SWAPS, len(SWAPS)):
        if R.random() < 0.45:
            question = re.sub(pattern, R.choice(options), question)
    question = re.sub(r"^(Give me the count of|Whats the number of) (.*?) (are|have) there\?$", r"\1 \2", question)
    if R.random() < 0.25:
        question = R.choice(["hey ", "pls ", "Quick one: ", "Just curious, ", "ok so "]) + question[0].lower() + question[1:]
    if R.random() < 0.25:
        question = question.rstrip("?")
    if R.random() < 0.15:
        question = question.lower()
    if R.random() < 0.2:  # one small typing mistake in a longer plain word
        words = question.split(" ")
        spots = [i for i, w in enumerate(words) if len(w) > 5 and w.isalpha() and w.islower()]
        if spots:
            i = R.choice(spots)
            w = words[i]
            at = R.randint(1, len(w) - 3)
            words[i] = R.choice([w[:at] + w[at + 1 :], w[:at] + w[at + 1] + w[at] + w[at + 2 :]])
        question = " ".join(words)
    return question


FAMILIES = {
    f_contains: 3, f_name_shape: 4, f_no_skill: 3, f_two_words: 3, f_either: 3, f_buckets: 4, f_weekday: 3, f_days: 3, f_map: 2, f_round: 2,
    f_top_n_each: 4, f_cumulative: 2, f_ratio: 2, f_two_havings: 4, f_spread: 3, f_top_in_both: 3, f_order: 3, f_hindi: 5,
    f_list: 3, f_all: 2, f_count: 5, f_distinct: 4, f_measure: 4, f_dates: 1, f_percent: 4, f_difference: 3, f_month_change: 2,
    f_group_count: 4, f_group_measure: 4, f_top_count: 4, f_top_measure: 4, f_nth: 4, f_having: 4, f_most_distinct: 2, f_known: 2, f_per_time: 3,
    f_never: 6, f_both: 5, f_above_average: 6, f_compare_to_one: 5, f_best_in_each: 6, f_average_count: 4, f_percent_by_group: 4,
    f_two_periods: 4, f_every_value: 4, f_inside_top: 4, f_versus_group: 4, f_running: 2,
}


def plain(text):
    return re.sub(r"\W+", " ", text.lower()).strip()


def runs(sql):
    """Check the SQL on the real database. Return an error message, or an empty string."""
    con = sqlite3.connect(f"{DATABASE.as_uri()}?mode=ro", uri=True)
    con.execute("PRAGMA mmap_size=4294967296")
    try:
        con.execute("EXPLAIN " + sql).fetchall()
        return ""
    except sqlite3.Error as error:
        return str(error)
    finally:
        con.close()


def schema_text(tables):
    """Describe a Spider database in the same style as the jobs table."""
    lines = [f"{t}({', '.join(c['name'] + ' ' + c['type'].split('(')[0].upper() for c in info['columns'])})" for t, info in tables.items()]
    keys = [f"{t}.{k['from']} = {k['table']}.{k['to'] or k['from']}" for t, info in tables.items() for k in info["foreign_keys"]]
    return "\n".join(lines + (["Links: " + ", ".join(keys)] if keys else []))


def spider_rows(split, count, longest):
    schemas = json.loads((SPIDER / "schemas.json").read_text())
    rows = json.loads((SPIDER / f"{split}.json").read_text())
    texts = {d: schema_text(schemas[d]) for d in {r["db_id"] for r in rows}}
    rows = [r for r in rows if len(texts[r["db_id"]]) <= longest]
    random.Random(11).shuffle(rows)
    return [
        {"question": r["question"], "sql": re.sub(r"\s+", " ", r["query"]).strip(), "schema": texts[r["db_id"]], "db": r["db_id"]}
        for r in rows[:count]
    ]


def main():
    tests = [(t["question"], t["sql"]) for t in TESTS] + new_questions.REWORDED + new_questions.NEW_SQL + final_questions.JOBS
    blocked = {plain(text) for pair in tests for text in pair}
    made, seen, kinds = [], set(blocked), Counter()
    families, weights = list(FAMILIES), list(FAMILIES.values())
    while len(made) < JOBS_TRAIN + JOBS_VALID:
        family = R.choices(families, weights)[0]
        pair = family()
        if not pair or not pair[1]:
            continue
        question, sql = pair[0][0].upper() + pair[0][1:], pair[1]
        if family is not f_hindi and R.random() < 0.6:
            question = casual(question)
        if plain(question) in seen or plain(sql) in seen:
            continue
        seen |= {plain(question), plain(sql)}
        kinds[family.__name__] += 1
        made.append({"question": question, "sql": sql})
    with ProcessPoolExecutor(6) as pool:
        errors = [(m["sql"], e) for m, e in zip(made, pool.map(runs, [m["sql"] for m in made], chunksize=50)) if e]
    if errors:
        raise SystemExit(f"{len(errors)} broken queries, such as {errors[0]}")
    valid, train = made[:JOBS_VALID], made[JOBS_VALID:]
    # Outside questions: the original model's own answer where it was right, the human answer where it was wrong.
    outside = [json.loads(x) for x in (OUTPUT / "spider_answers.jsonl").read_text().splitlines()]
    outside = [{"question": x["question"], "sql": (x["own"] if x["correct"] else x["gold"]).rstrip("; "), "schema": x["schema"], "db": x["db"]} for x in outside]
    train += outside
    valid += spider_rows("validation", SPIDER_VALID, 2200)
    R.shuffle(train)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("valid", valid)):
        (OUTPUT / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{len(train)} training questions ({len(outside)} from other databases), {len(valid)} validation questions")
    print(dict(kinds))


if __name__ == "__main__":
    main()
