"""Final test, written and locked before the second LoRA's training data was made.

jobs:   the jobs table, in everyday wording
other:  two made-up databases (farms and podcasts) that are in no training data
"""

import random
import sqlite3
from pathlib import Path

MID = "(salary_min + salary_max) / 2.0"

JOBS = [
    ("yo how many jobs r on Snagajob for Paralegals", "SELECT COUNT(*) FROM jobs WHERE job_portal = 'Snagajob' AND job_title = 'Paralegal'"),
    ("Germany me ladkiyon ke liye kitni full-time jobs hain?", "SELECT COUNT(*) FROM jobs WHERE country = 'Germany' AND gender_preference = 'Female' AND work_type = 'Full-Time'"),
    ("Kis sector ki average salary sabse kam hai?", f"SELECT sector FROM jobs GROUP BY sector ORDER BY AVG({MID}) LIMIT 1"),
    ("I hold an MCA and have 6 years behind me. How many openings in Singapore fit me?", "SELECT COUNT(*) FROM jobs WHERE qualification = 'MCA' AND country = 'Singapore' AND min_experience <= 6 AND max_experience >= 6"),
    ("Put the work types in order from most to least openings", "SELECT work_type FROM jobs GROUP BY work_type ORDER BY COUNT(*) DESC"),
    ("Which employers have nothing at all for Teachers in Peru? A count is enough.", "SELECT COUNT(*) FROM (SELECT company FROM jobs EXCEPT SELECT company FROM jobs WHERE job_title = 'Teacher' AND country = 'Peru')"),
    ("How many firms recruit Accountants in Norway and in Sweden too?", "SELECT COUNT(*) FROM (SELECT company FROM jobs WHERE job_title = 'Accountant' AND country = 'Norway' INTERSECT SELECT company FROM jobs WHERE job_title = 'Accountant' AND country = 'Sweden')"),
    ("What does the best paid Psychologist listing offer at the top end?", "SELECT MAX(salary_max) FROM jobs WHERE job_title = 'Psychologist'"),
    ("In which country do Civil Engineers earn the most on average?", f"SELECT country FROM jobs WHERE job_title = 'Civil Engineer' GROUP BY country ORDER BY AVG({MID}) DESC LIMIT 1"),
    ("How many states are company head offices spread over, not counting unknown?", "SELECT COUNT(DISTINCT company_state) FROM jobs WHERE company_state != 'Unknown'"),
    ("What share of all openings, in percent, sits in the five biggest sectors by number of openings?", "SELECT 100.0 * COUNT(*) / (SELECT COUNT(*) FROM jobs) FROM jobs WHERE sector IN (SELECT sector FROM jobs GROUP BY sector ORDER BY COUNT(*) DESC LIMIT 5)"),
    ("How many openings appeared in the first week of January 2023, from the 1st to the 7th?", "SELECT COUNT(*) FROM jobs WHERE posting_date BETWEEN '2023-01-01' AND '2023-01-07'"),
    ("Which cities start with the letter Z?", "SELECT DISTINCT city FROM jobs WHERE city LIKE 'Z%'"),
    ("How many companies own a website address that ends in .org?", "SELECT COUNT(DISTINCT company) FROM jobs WHERE company_website LIKE '%.org'"),
    ("On which single day were the most jobs posted?", "SELECT posting_date FROM jobs GROUP BY posting_date ORDER BY COUNT(*) DESC LIMIT 1"),
    ("How many jobs have a maximum salary that is at least double the minimum salary?", "SELECT COUNT(*) FROM jobs WHERE salary_max >= 2 * salary_min"),
    ("Is the average salary higher for interns or for contract workers? Give me the average for both.", f"SELECT work_type, AVG({MID}) FROM jobs WHERE work_type IN ('Intern', 'Contract') GROUP BY work_type"),
    ("Leaving out every title with the word Manager in it, how many job titles are there?", "SELECT COUNT(DISTINCT job_title) FROM jobs WHERE job_title NOT LIKE '%Manager%'"),
    ("What is the average number of different sectors that hire in a country?", "SELECT AVG(n) FROM (SELECT COUNT(DISTINCT sector) AS n FROM jobs GROUP BY country)"),
    ("How many jobs were posted in the second half of 2022?", "SELECT COUNT(*) FROM jobs WHERE posting_date BETWEEN '2022-07-01' AND '2022-12-31'"),
    ("Which countries have more PhD openings than India does?", "SELECT country FROM jobs WHERE qualification = 'PhD' GROUP BY country HAVING COUNT(*) > (SELECT COUNT(*) FROM jobs WHERE qualification = 'PhD' AND country = 'India')"),
    ("How many jobs are in the same city as the company's head office?", "SELECT COUNT(*) FROM jobs WHERE city = company_city"),
    ("Name the job title with the fewest listings on Dice", "SELECT job_title FROM jobs WHERE job_portal = 'Dice' GROUP BY job_title ORDER BY COUNT(*) LIMIT 1"),
    ("How many jobs pay at least 60000 at the bottom and at most 90000 at the top?", "SELECT COUNT(*) FROM jobs WHERE salary_min >= 60000 AND salary_max <= 90000"),
    ("Per gender preference, which country has the most openings?", "SELECT gender_preference, country FROM (SELECT gender_preference, country, ROW_NUMBER() OVER (PARTITION BY gender_preference ORDER BY COUNT(*) DESC) AS r FROM jobs GROUP BY gender_preference, country) WHERE r = 1"),
]
FARM_SCHEMA = """farms(farm_id INTEGER, name TEXT, village TEXT, area_acres REAL, organic TEXT)
crops(crop_id INTEGER, name TEXT, season TEXT)
harvests(harvest_id INTEGER, farm_id INTEGER, crop_id INTEGER, harvested_on TEXT, quantity_kg INTEGER)
buyers(buyer_id INTEGER, name TEXT, city TEXT)
sales(sale_id INTEGER, harvest_id INTEGER, buyer_id INTEGER, sold_kg INTEGER, price_per_kg REAL)
Links: harvests.farm_id = farms.farm_id, harvests.crop_id = crops.crop_id, sales.harvest_id = harvests.harvest_id, sales.buyer_id = buyers.buyer_id
Notes:
- organic: Yes, No
- season: Summer, Winter, Monsoon
- harvested_on looks like 2025-03-14"""
GROWN = "harvests h JOIN farms f ON h.farm_id = f.farm_id JOIN crops c ON h.crop_id = c.crop_id"
SOLD = "sales s JOIN harvests h ON s.harvest_id = h.harvest_id JOIN farms f ON h.farm_id = f.farm_id JOIN crops c ON h.crop_id = c.crop_id JOIN buyers b ON s.buyer_id = b.buyer_id"
FARMS = [
    ("How many organic farms are there?", "SELECT COUNT(*) FROM farms WHERE organic = 'Yes'"),
    ("Which crop was harvested in the largest total quantity?", f"SELECT c.name FROM {GROWN} GROUP BY c.crop_id ORDER BY SUM(h.quantity_kg) DESC LIMIT 1"),
    ("Give the names of farms that have never harvested anything", "SELECT name FROM farms WHERE farm_id NOT IN (SELECT farm_id FROM harvests)"),
    ("Which buyer spent the most money in total?", f"SELECT b.name FROM {SOLD} GROUP BY b.buyer_id ORDER BY SUM(s.sold_kg * s.price_per_kg) DESC LIMIT 1"),
    ("What is the total income of each farm?", f"SELECT f.name, SUM(s.sold_kg * s.price_per_kg) FROM {SOLD} GROUP BY f.farm_id"),
    ("What is the average harvest quantity for each season?", f"SELECT c.season, AVG(h.quantity_kg) FROM {GROWN} GROUP BY c.season"),
    ("How many different crops does each farm grow? Show the farm names.", f"SELECT f.name, COUNT(DISTINCT h.crop_id) FROM {GROWN} GROUP BY f.farm_id"),
    ("Which farms have harvested both Rice and Wheat?", f"SELECT f.name FROM {GROWN} WHERE c.name IN ('Rice', 'Wheat') GROUP BY f.farm_id HAVING COUNT(DISTINCT c.name) = 2"),
    ("How many harvests happened in April 2025?", "SELECT COUNT(*) FROM harvests WHERE harvested_on LIKE '2025-04%'"),
    ("Which village has the largest total farm area?", "SELECT village FROM farms GROUP BY village ORDER BY SUM(area_acres) DESC LIMIT 1"),
    ("List the buyers who have not bought anything", "SELECT name FROM buyers WHERE buyer_id NOT IN (SELECT buyer_id FROM sales)"),
    ("What percentage of the harvested kilograms came from organic farms?", f"SELECT 100.0 * SUM(CASE WHEN f.organic = 'Yes' THEN h.quantity_kg ELSE 0 END) / SUM(h.quantity_kg) FROM {GROWN}"),
    ("Who buys Mango? List each buyer once.", f"SELECT DISTINCT b.name FROM {SOLD} WHERE c.name = 'Mango'"),
    ("What is the highest price per kg ever paid for Rice?", f"SELECT MAX(s.price_per_kg) FROM {SOLD} WHERE c.name = 'Rice'"),
    ("Which farms are bigger than the average farm?", "SELECT name FROM farms WHERE area_acres > (SELECT AVG(area_acres) FROM farms)"),
    ("How many buyers bought from more than 5 different farms?", f"SELECT COUNT(*) FROM (SELECT b.buyer_id FROM {SOLD} GROUP BY b.buyer_id HAVING COUNT(DISTINCT f.farm_id) > 5)"),
    ("How many kilograms did buyers from Nagpur buy in total?", "SELECT SUM(s.sold_kg) FROM sales s JOIN buyers b ON s.buyer_id = b.buyer_id WHERE b.city = 'Nagpur'"),
    ("For each village, which farm harvested the most kilograms?", f"SELECT village, name FROM (SELECT f.village, f.name, ROW_NUMBER() OVER (PARTITION BY f.village ORDER BY SUM(h.quantity_kg) DESC) AS r FROM {GROWN} GROUP BY f.farm_id) WHERE r = 1"),
    ("What is the second most harvested crop by number of harvests?", f"SELECT c.name FROM {GROWN} GROUP BY c.crop_id ORDER BY COUNT(*) DESC LIMIT 1 OFFSET 1"),
    ("How much harvest is still unsold? Give the total kilograms harvested minus the total kilograms sold.", "SELECT (SELECT SUM(quantity_kg) FROM harvests) - (SELECT SUM(sold_kg) FROM sales)"),
]
PODCAST_SCHEMA = """shows(show_id INTEGER, title TEXT, topic TEXT, host_id INTEGER, started_year INTEGER)
hosts(host_id INTEGER, name TEXT, country TEXT)
episodes(episode_id INTEGER, show_id INTEGER, title TEXT, released_on TEXT, length_minutes INTEGER)
listeners(listener_id INTEGER, username TEXT, country TEXT, premium INTEGER)
plays(play_id INTEGER, episode_id INTEGER, listener_id INTEGER, minutes_heard INTEGER, rating INTEGER)
Links: shows.host_id = hosts.host_id, episodes.show_id = shows.show_id, plays.episode_id = episodes.episode_id, plays.listener_id = listeners.listener_id
Notes:
- premium is 1 for paying listeners and 0 for free ones
- rating is 1 to 5, or NULL if the listener gave no rating
- topic: Comedy, News, Science, Sports, History"""
HEARD = "plays p JOIN episodes e ON p.episode_id = e.episode_id JOIN shows s ON e.show_id = s.show_id JOIN hosts h ON s.host_id = h.host_id JOIN listeners l ON p.listener_id = l.listener_id"
PODCASTS = [
    ("How many premium listeners are there?", "SELECT COUNT(*) FROM listeners WHERE premium = 1"),
    ("Which show has the most plays?", f"SELECT s.title FROM {HEARD} GROUP BY s.show_id ORDER BY COUNT(*) DESC LIMIT 1"),
    ("What is the average rating of each show?", f"SELECT s.title, AVG(p.rating) FROM {HEARD} GROUP BY s.show_id"),
    ("Which hosts do not have a show?", "SELECT name FROM hosts WHERE host_id NOT IN (SELECT host_id FROM shows)"),
    ("How many plays were left without a rating?", "SELECT COUNT(*) FROM plays WHERE rating IS NULL"),
    ("What is the longest episode? Give its title.", "SELECT title FROM episodes ORDER BY length_minutes DESC LIMIT 1"),
    ("How many episodes were released in each year?", "SELECT substr(released_on, 1, 4), COUNT(*) FROM episodes GROUP BY 1"),
    ("Which topic is heard for the most minutes in total?", f"SELECT s.topic FROM {HEARD} GROUP BY s.topic ORDER BY SUM(p.minutes_heard) DESC LIMIT 1"),
    ("How many plays did listeners finish, meaning they heard the full length of the episode?", "SELECT COUNT(*) FROM plays p JOIN episodes e ON p.episode_id = e.episode_id WHERE p.minutes_heard >= e.length_minutes"),
    ("Show each host's name with the number of shows they have, including hosts with none", "SELECT h.name, COUNT(s.show_id) FROM hosts h LEFT JOIN shows s ON s.host_id = h.host_id GROUP BY h.host_id"),
    ("How many listeners never played anything?", "SELECT COUNT(*) FROM listeners WHERE listener_id NOT IN (SELECT listener_id FROM plays)"),
    ("Do premium listeners hear more minutes per play than free ones? Give the average for each group.", "SELECT l.premium, AVG(p.minutes_heard) FROM plays p JOIN listeners l ON p.listener_id = l.listener_id GROUP BY l.premium"),
    ("Which listeners have played both Comedy and Science shows? Give usernames.", f"SELECT l.username FROM {HEARD} WHERE s.topic IN ('Comedy', 'Science') GROUP BY l.listener_id HAVING COUNT(DISTINCT s.topic) = 2"),
    ("What is the average number of episodes per show?", "SELECT AVG(n) FROM (SELECT COUNT(*) AS n FROM episodes GROUP BY show_id)"),
    ("How many plays came from the same country as the host of the show?", f"SELECT COUNT(*) FROM {HEARD} WHERE h.country = l.country"),
    ("Which episodes are longer than 100 minutes? Give the titles.", "SELECT title FROM episodes WHERE length_minutes > 100"),
    ("Which host has the highest average rating?", f"SELECT h.name FROM {HEARD} GROUP BY h.host_id ORDER BY AVG(p.rating) DESC LIMIT 1"),
    ("What percentage of plays got 5 stars, counting only rated plays?", "SELECT 100.0 * SUM(rating = 5) / COUNT(rating) FROM plays"),
    ("For each topic, how many different listeners are there?", f"SELECT s.topic, COUNT(DISTINCT p.listener_id) FROM {HEARD} GROUP BY s.topic"),
    ("Which country has the most listeners?", "SELECT country FROM listeners GROUP BY country ORDER BY COUNT(*) DESC LIMIT 1"),
]


def save(path, tables):
    Path(path).unlink(missing_ok=True)
    con = sqlite3.connect(path)
    for name, (columns, rows) in tables.items():
        con.execute(f"CREATE TABLE {name}({columns})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(rows[0]))})", rows)
    con.commit()
    con.close()


def columns_of(schema):
    return dict(line[:-1].split("(", 1) for line in schema.split("Links:")[0].strip().splitlines())


def build_farms(path):
    r, c = random.Random(5), columns_of(FARM_SCHEMA)
    farms = [(i, f"Farm {i}", r.choice(["Rampur", "Sonpur", "Kheda", "Belgaon"]), round(r.uniform(2, 40), 1), r.choice(["Yes", "No", "No"])) for i in range(1, 25)]
    crops = [(i + 1, n, s) for i, (n, s) in enumerate([("Rice", "Monsoon"), ("Wheat", "Winter"), ("Mango", "Summer"), ("Maize", "Monsoon"), ("Onion", "Winter"), ("Tomato", "Summer")])]
    harvests = [(i, r.randint(1, 21), r.choice([1, 1, 2, 2, 2, 3, 4, 5, 6]), f"2025-{r.randint(1, 9):02d}-{r.randint(1, 28):02d}", r.randint(200, 5000)) for i in range(1, 161)]
    buyers = [(i, f"Buyer {i}", r.choice(["Nagpur", "Indore", "Surat"])) for i in range(1, 31)]
    sales = []
    for i, h in enumerate(r.choices(harvests, k=170), 1):
        sales.append((i, h[0], r.randint(1, 26), r.randint(20, h[4] // 6), round(r.uniform(10, 90), 2)))
    save(path, {"farms": (c["farms"], farms), "crops": (c["crops"], crops), "harvests": (c["harvests"], harvests), "buyers": (c["buyers"], buyers), "sales": (c["sales"], sales)})


def build_podcasts(path):
    r, c = random.Random(6), columns_of(PODCAST_SCHEMA)
    places = ["India", "USA", "Kenya", "Brazil", "Japan"]
    hosts = [(i, f"Host {i}", r.choice(places)) for i in range(1, 16)]
    shows = [(i, f"Show {i}", r.choice(["Comedy", "News", "Science", "Sports", "History"]), r.randint(1, 12), r.randint(2015, 2024)) for i in range(1, 21)]
    lengths = r.sample(range(12, 130), 110)
    episodes = [(i, r.randint(1, 20), f"Episode {i}", f"{r.randint(2022, 2025)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}", lengths[i - 1]) for i in range(1, 111)]
    listeners = [(i, f"user{i}", r.choice(places), int(r.random() < 0.35)) for i in range(1, 121)]
    plays = []
    for i in range(1, 901):
        e = r.choice(episodes)
        plays.append((i, e[0], r.randint(1, 108), e[4] if r.random() < 0.3 else r.randint(1, e[4]), r.choice([None, 1, 2, 3, 4, 5, 5])))
    save(path, {"shows": (c["shows"], shows), "hosts": (c["hosts"], hosts), "episodes": (c["episodes"], episodes), "listeners": (c["listeners"], listeners), "plays": (c["plays"], plays)})


ALSO_CORRECT = {}
