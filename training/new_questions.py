"""60 extra questions that check for overfitting. Written after training and never trained on.

reworded:     skills from training, asked in casual, messy or Hinglish wording
new_sql:      kinds of SQL that the jobs training questions never used
new_database: a made-up database about electric car charging
"""

import random
import sqlite3
from pathlib import Path

MID = "(salary_min + salary_max) / 2.0"

REWORDED = [
    ("hey can u tell me how many openings r there in Kenya", "SELECT COUNT(*) FROM jobs WHERE country = 'Kenya'"),
    ("India me kitni internships hain?", "SELECT COUNT(*) FROM jobs WHERE country = 'India' AND work_type = 'Intern'"),
    ("PhD walon ke liye sabse zyada jobs kis country me hain?", "SELECT country FROM jobs WHERE qualification = 'PhD' GROUP BY country ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Dentists aside, I only care about nurses. How many Registered Nurse posts are up?", "SELECT COUNT(*) FROM jobs WHERE job_title = 'Registered Nurse'"),
    ("I just graduated and have zero experience. How many part-time gigs in Ireland would take me?", "SELECT COUNT(*) FROM jobs WHERE min_experience = 0 AND work_type = 'Part-Time' AND country = 'Ireland'"),
    ("whats the avg pay for a data enginer in japan", f"SELECT AVG({MID}) FROM jobs WHERE job_title = 'Data Engineer' AND country = 'Japan'"),
    ("My friend wants to move to Oslo. Which firm there is hiring the most?", "SELECT company FROM jobs WHERE city = 'Oslo' GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Rank-wise, which sector comes 4th if we go by number of openings on Monster?", "SELECT sector FROM jobs WHERE job_portal = 'Monster' GROUP BY sector ORDER BY COUNT(*) DESC LIMIT 1 OFFSET 3"),
    ("Are there firms with nothing for PhD holders in Nepal? Give me just the count.", "SELECT COUNT(*) FROM (SELECT company FROM jobs EXCEPT SELECT company FROM jobs WHERE country = 'Nepal' AND qualification = 'PhD')"),
    ("Tell me the busiest month ever for new Accountant postings", "SELECT substr(posting_date, 1, 7) FROM jobs WHERE job_title = 'Accountant' GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Out of every hundred Teacher openings, how many are contract based?", "SELECT 100.0 * SUM(work_type = 'Contract') / COUNT(*) FROM jobs WHERE job_title = 'Teacher'"),
    ("Is Glassdoor carrying more listings than Indeed? Show me by how many.", "SELECT SUM(job_portal = 'Glassdoor') - SUM(job_portal = 'Indeed') FROM jobs"),
    ("For every degree, name the title that shows up the most in Mexico", "SELECT qualification, job_title FROM (SELECT qualification, job_title, ROW_NUMBER() OVER (PARTITION BY qualification ORDER BY COUNT(*) DESC) AS r FROM jobs WHERE country = 'Mexico' GROUP BY qualification, job_title) WHERE r = 1"),
    ("Which titles pay better than a Teacher does, on average?", f"SELECT job_title FROM jobs GROUP BY job_title HAVING AVG({MID}) > (SELECT AVG({MID}) FROM jobs WHERE job_title = 'Teacher')"),
    ("Number of employers advertising an Architect role in Egypt as well as in Greece", "SELECT COUNT(*) FROM (SELECT company FROM jobs WHERE job_title = 'Architect' AND country = 'Egypt' INTERSECT SELECT company FROM jobs WHERE job_title = 'Architect' AND country = 'Greece')"),
    ("If I pick a typical city, how many MBA openings should I expect to see there?", "SELECT AVG(n) FROM (SELECT COUNT(*) AS n FROM jobs WHERE qualification = 'MBA' GROUP BY city)"),
    ("How crowded was Christmas Day 2022 for new posts?", "SELECT COUNT(*) FROM jobs WHERE posting_date = '2022-12-25'"),
    ("How many nations have under 7400 openings?", "SELECT COUNT(*) FROM (SELECT country FROM jobs GROUP BY country HAVING COUNT(*) < 7400)"),
    ("Which boss runs the company with the most ads? Skip the ones we don't know.", "SELECT company_ceo FROM jobs WHERE company_ceo != 'Unknown' GROUP BY company_ceo ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Openings whose pay beats what their own sector normally pays: how many?", f"SELECT COUNT(*) FROM jobs JOIN (SELECT sector AS g, AVG({MID}) AS a FROM jobs GROUP BY sector) ON sector = g WHERE {MID} > a"),
]
NEW_SQL = [
    ("How many jobs have a job title containing the word Engineer?", "SELECT COUNT(*) FROM jobs WHERE job_title LIKE '%Engineer%'"),
    ("How many jobs do not mention communication in the skills?", "SELECT COUNT(*) FROM jobs WHERE skills NOT LIKE '%communication%'"),
    ("Group jobs into small (company size under 50000), medium (50000 to 99999) and large (100000 or more) and count each group", "SELECT CASE WHEN company_size < 50000 THEN 'small' WHEN company_size < 100000 THEN 'medium' ELSE 'large' END, COUNT(*) FROM jobs GROUP BY 1"),
    ("What are the 3 most common job titles in each work type?", "SELECT work_type, job_title FROM (SELECT work_type, job_title, ROW_NUMBER() OVER (PARTITION BY work_type ORDER BY COUNT(*) DESC) AS r FROM jobs GROUP BY work_type, job_title) WHERE r <= 3"),
    ("Which job title is the second most common in each qualification?", "SELECT qualification, job_title FROM (SELECT qualification, job_title, ROW_NUMBER() OVER (PARTITION BY qualification ORDER BY COUNT(*) DESC) AS r FROM jobs GROUP BY qualification, job_title) WHERE r = 2"),
    ("How many jobs were posted on a Sunday?", "SELECT COUNT(*) FROM jobs WHERE strftime('%w', posting_date) = '0'"),
    ("How many days are there between the first and the last posting?", "SELECT julianday(MAX(posting_date)) - julianday(MIN(posting_date)) FROM jobs"),
    ("How many jobs are either in France or need an MBA?", "SELECT COUNT(*) FROM jobs WHERE country = 'France' OR qualification = 'MBA'"),
    ("Which country is the furthest north, going by latitude?", "SELECT country FROM jobs ORDER BY latitude DESC LIMIT 1"),
    ("How many countries lie south of the equator?", "SELECT COUNT(DISTINCT country) FROM jobs WHERE latitude < 0"),
    ("What is the average salary in India, rounded to the nearest whole number?", f"SELECT ROUND(AVG({MID})) FROM jobs WHERE country = 'India'"),
    ("What is the average width of the experience range, meaning maximum minus minimum experience?", "SELECT AVG(max_experience - min_experience) FROM jobs"),
    ("Which country name is the longest?", "SELECT country FROM jobs ORDER BY LENGTH(country) DESC LIMIT 1"),
    ("How many companies have a name starting with the letter A?", "SELECT COUNT(DISTINCT company) FROM jobs WHERE company LIKE 'A%'"),
    ("How many jobs ask for both Python and SQL in the skills?", "SELECT COUNT(*) FROM jobs WHERE skills LIKE '%Python%' AND skills LIKE '%SQL%'"),
    ("What is the ratio of internships to full-time jobs?", "SELECT 1.0 * SUM(work_type = 'Intern') / SUM(work_type = 'Full-Time') FROM jobs"),
    ("How many job titles have more than 12000 jobs and at least 3 different roles?", "SELECT COUNT(*) FROM (SELECT job_title FROM jobs GROUP BY job_title HAVING COUNT(*) > 12000 AND COUNT(DISTINCT role) >= 3)"),
    ("Show the running total of postings by month", "SELECT m, SUM(n) OVER (ORDER BY m) FROM (SELECT substr(posting_date, 1, 7) AS m, COUNT(*) AS n FROM jobs GROUP BY 1)"),
    ("For each year, what share of the jobs in percent were internships?", "SELECT substr(posting_date, 1, 4), 100.0 * SUM(work_type = 'Intern') / COUNT(*) FROM jobs GROUP BY 1"),
    ("What is the gap between the highest and the lowest country average salary?", f"SELECT MAX(a) - MIN(a) FROM (SELECT AVG({MID}) AS a FROM jobs GROUP BY country)"),
]
CHARGING_SCHEMA = """stations(station_id INTEGER, name TEXT, city TEXT, opened_on TEXT)
chargers(charger_id INTEGER, station_id INTEGER, plug_type TEXT, power_kw INTEGER)
drivers(driver_id INTEGER, name TEXT, home_city TEXT, car_brand TEXT)
charges(charge_id INTEGER, charger_id INTEGER, driver_id INTEGER, started_at TEXT, minutes INTEGER, energy_kwh REAL, cost REAL)
Links: chargers.station_id = stations.station_id, charges.charger_id = chargers.charger_id, charges.driver_id = drivers.driver_id
Notes:
- started_at looks like 2025-03-14 18:05:00. opened_on looks like 2024-01-31.
- plug_type: CCS, Type 2, CHAdeMO
- car_brand: Tata, MG, Hyundai, BYD, Kia
- cities: Pune, Delhi, Jaipur, Mumbai, Chennai"""
FULL = "charges c JOIN chargers h ON c.charger_id = h.charger_id JOIN stations s ON h.station_id = s.station_id"
NEW_DATABASE = [
    ("How many stations are in Pune?", "SELECT COUNT(*) FROM stations WHERE city = 'Pune'"),
    ("What is the total cost of all charges by drivers of Tata cars?", "SELECT SUM(c.cost) FROM charges c JOIN drivers d ON c.driver_id = d.driver_id WHERE d.car_brand = 'Tata'"),
    ("Which station sold the most energy?", f"SELECT s.name FROM {FULL} GROUP BY s.station_id ORDER BY SUM(c.energy_kwh) DESC LIMIT 1"),
    ("List the names of drivers who have never charged", "SELECT name FROM drivers WHERE driver_id NOT IN (SELECT driver_id FROM charges)"),
    ("Which stations have no chargers?", "SELECT name FROM stations WHERE station_id NOT IN (SELECT station_id FROM chargers)"),
    ("What is the average charging time in minutes for each plug type?", "SELECT h.plug_type, AVG(c.minutes) FROM charges c JOIN chargers h ON c.charger_id = h.charger_id GROUP BY h.plug_type"),
    ("How many chargers does each station have? Include stations with zero chargers.", "SELECT s.name, COUNT(h.charger_id) FROM stations s LEFT JOIN chargers h ON h.station_id = s.station_id GROUP BY s.station_id"),
    ("Which driver spent the most money?", "SELECT d.name FROM charges c JOIN drivers d ON c.driver_id = d.driver_id GROUP BY d.driver_id ORDER BY SUM(c.cost) DESC LIMIT 1"),
    ("How many charges took place outside the driver's home city?", f"SELECT COUNT(*) FROM {FULL} JOIN drivers d ON c.driver_id = d.driver_id WHERE d.home_city != s.city"),
    ("Which car brand has the highest average energy per charge?", "SELECT d.car_brand FROM charges c JOIN drivers d ON c.driver_id = d.driver_id GROUP BY d.car_brand ORDER BY AVG(c.energy_kwh) DESC LIMIT 1"),
    ("How many charges started in March 2025?", "SELECT COUNT(*) FROM charges WHERE started_at LIKE '2025-03%'"),
    ("Which stations have both CCS and CHAdeMO plugs?", "SELECT s.name FROM stations s JOIN chargers h ON h.station_id = s.station_id WHERE h.plug_type IN ('CCS', 'CHAdeMO') GROUP BY s.station_id HAVING COUNT(DISTINCT h.plug_type) = 2"),
    ("What is the most powerful charger's power in each city?", "SELECT s.city, MAX(h.power_kw) FROM stations s JOIN chargers h ON h.station_id = s.station_id GROUP BY s.city"),
    ("How many drivers have charged more than 10 times?", "SELECT COUNT(*) FROM (SELECT driver_id FROM charges GROUP BY driver_id HAVING COUNT(*) > 10)"),
    ("What percentage of charges lasted longer than one hour?", "SELECT 100.0 * SUM(minutes > 60) / COUNT(*) FROM charges"),
    ("What is the average cost per kWh across all charges, as total cost divided by total energy?", "SELECT SUM(cost) / SUM(energy_kwh) FROM charges"),
    ("Which station in each city earned the most money?", f"SELECT city, name FROM (SELECT s.city, s.name, ROW_NUMBER() OVER (PARTITION BY s.city ORDER BY SUM(c.cost) DESC) AS r FROM {FULL} GROUP BY s.station_id) WHERE r = 1"),
    ("Which drivers have charged in at least 5 different cities?", f"SELECT d.name FROM {FULL} JOIN drivers d ON c.driver_id = d.driver_id GROUP BY d.driver_id HAVING COUNT(DISTINCT s.city) >= 5"),
    ("How many charges cost more than the average charge?", "SELECT COUNT(*) FROM charges WHERE cost > (SELECT AVG(cost) FROM charges)"),
    ("What was the total income of stations opened before 2024?", f"SELECT SUM(c.cost) FROM {FULL} WHERE s.opened_on < '2024-01-01'"),
]
# Other answers that are just as right.
ALSO_CORRECT = {
    "How many days are there between the first and the last posting?": "SELECT julianday(MAX(posting_date)) - julianday(MIN(posting_date)) + 1 FROM jobs",
}


def build_charging(path):
    """Create the made-up database. The same seed always gives the same data."""
    r = random.Random(42)
    Path(path).unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE stations(station_id INTEGER, name TEXT, city TEXT, opened_on TEXT);"
        "CREATE TABLE chargers(charger_id INTEGER, station_id INTEGER, plug_type TEXT, power_kw INTEGER);"
        "CREATE TABLE drivers(driver_id INTEGER, name TEXT, home_city TEXT, car_brand TEXT);"
        "CREATE TABLE charges(charge_id INTEGER, charger_id INTEGER, driver_id INTEGER, started_at TEXT, minutes INTEGER, energy_kwh REAL, cost REAL);"
    )
    cities = ["Pune", "Delhi", "Jaipur", "Mumbai", "Chennai"]
    stations = [(i, f"Station {chr(64 + i)}", r.choice(cities) if i > 5 else cities[i - 1], f"{r.choice([2022, 2023, 2024])}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}") for i in range(1, 19)]
    chargers = [(i, r.randint(1, 15), r.choice(["CCS", "Type 2", "CHAdeMO"]), r.choice([7, 11, 22, 50, 60, 120, 150])) for i in range(1, 46)]
    drivers = [(i, f"Driver {i}", r.choice(cities), r.choice(["Tata", "MG", "Hyundai", "BYD", "Kia"])) for i in range(1, 91)]
    charges = []
    for i in range(1, 801):
        energy = round(r.uniform(4, 60), 1)
        when = f"2025-{r.randint(1, 6):02d}-{r.randint(1, 28):02d} {r.randint(0, 23):02d}:{r.randint(0, 59):02d}:00"
        charges.append((i, r.randint(1, 45), r.randint(1, 80), when, r.randint(10, 120), energy, round(energy * r.uniform(12, 22), 2)))
    for table, rows in (("stations", stations), ("chargers", chargers), ("drivers", drivers), ("charges", charges)):
        con.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(rows[0]))})", rows)
    con.commit()
    con.close()
