"""60 hand-written test questions with correct SQL. Never used for training."""

MID = "(salary_min + salary_max) / 2.0"

EASY = [
    ("Show me everything in the jobs table", "SELECT * FROM jobs"),
    ("How many jobs are located in Germany?", "SELECT COUNT(*) FROM jobs WHERE country = 'Germany'"),
    ("List the different job portals", "SELECT DISTINCT job_portal FROM jobs"),
    ("Give me the job title and company for openings in Nepal that need a PhD", "SELECT job_title, company FROM jobs WHERE country = 'Nepal' AND qualification = 'PhD'"),
    ("How many internships are for women only?", "SELECT COUNT(*) FROM jobs WHERE work_type = 'Intern' AND gender_preference = 'Female'"),
    ("What is the biggest company size in the data?", "SELECT MAX(company_size) FROM jobs"),
    ("Which sectors are there?", "SELECT DISTINCT sector FROM jobs"),
    ("How many listings were posted on 15 August 2022?", "SELECT COUNT(*) FROM jobs WHERE posting_date = '2022-08-15'"),
    ("How many contract jobs are in Canada or Mexico?", "SELECT COUNT(*) FROM jobs WHERE work_type = 'Contract' AND country IN ('Canada', 'Mexico')"),
    ("How many jobs offer tuition reimbursement?", "SELECT COUNT(*) FROM jobs WHERE benefits LIKE '%Tuition Reimbursement%'"),
    ("What are the earliest and latest posting dates?", "SELECT MIN(posting_date), MAX(posting_date) FROM jobs"),
    ("What is the highest maximum salary offered in Japan?", "SELECT MAX(salary_max) FROM jobs WHERE country = 'Japan'"),
    ("How many jobs are on LinkedIn?", "SELECT COUNT(*) FROM jobs WHERE job_portal = 'LinkedIn'"),
    ("How many different roles exist under the Software Engineer title?", "SELECT COUNT(DISTINCT role) FROM jobs WHERE job_title = 'Software Engineer'"),
    ("How many companies have their head office in Texas?", "SELECT COUNT(DISTINCT company) FROM jobs WHERE company_state = 'Texas'"),
]
MEDIUM = [
    ("What is the average salary of full-time jobs in India?", f"SELECT AVG({MID}) FROM jobs WHERE work_type = 'Full-Time' AND country = 'India'"),
    ("Which 5 companies have the most job listings?", "SELECT company FROM jobs GROUP BY company ORDER BY COUNT(*) DESC, company LIMIT 5"),
    ("Which country has the fewest jobs?", "SELECT country FROM jobs GROUP BY country ORDER BY COUNT(*) LIMIT 1"),
    ("Show the average salary for every work type", f"SELECT work_type, AVG({MID}) FROM jobs GROUP BY work_type"),
    ("How many jobs were posted in each year?", "SELECT substr(posting_date, 1, 4), COUNT(*) FROM jobs GROUP BY 1"),
    ("Which qualification do Data Analyst jobs ask for most often?", "SELECT qualification FROM jobs WHERE job_title = 'Data Analyst' GROUP BY qualification ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Which job titles have more than 25000 listings?", "SELECT job_title FROM jobs GROUP BY job_title HAVING COUNT(*) > 25000"),
    ("I have 3 years of experience. How many jobs match that?", "SELECT COUNT(*) FROM jobs WHERE min_experience <= 3 AND max_experience >= 3"),
    ("What percentage of all jobs are part-time?", "SELECT 100.0 * SUM(work_type = 'Part-Time') / COUNT(*) FROM jobs"),
    ("How many jobs were posted from March to May 2022?", "SELECT COUNT(*) FROM jobs WHERE posting_date BETWEEN '2022-03-01' AND '2022-05-31'"),
    ("Which 3 cities have the most internships?", "SELECT city FROM jobs WHERE work_type = 'Intern' GROUP BY city ORDER BY COUNT(*) DESC LIMIT 3"),
    ("On average, how many listings does a company have?", "SELECT AVG(n) FROM (SELECT COUNT(*) AS n FROM jobs GROUP BY company)"),
    ("What is the average gap between the maximum and minimum salary?", "SELECT AVG(salary_max - salary_min) FROM jobs"),
    ("How many jobs in Australia are open to both men and women?", "SELECT COUNT(*) FROM jobs WHERE country = 'Australia' AND gender_preference = 'Both'"),
    ("Which CEO has the most listings? Leave out unknown CEOs.", "SELECT company_ceo FROM jobs WHERE company_ceo != 'Unknown' GROUP BY company_ceo ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Which month of 2022 had the fewest postings?", "SELECT substr(posting_date, 1, 7) FROM jobs WHERE posting_date LIKE '2022%' GROUP BY 1 ORDER BY COUNT(*) LIMIT 1"),
    ("How many jobs have no known company ticker?", "SELECT COUNT(*) FROM jobs WHERE company_ticker = 'Unknown'"),
    ("In the Technology sector, how many jobs are there for each gender preference?", "SELECT gender_preference, COUNT(*) FROM jobs WHERE sector = 'Technology' GROUP BY gender_preference"),
    ("How many sectors have fewer than 5000 jobs?", "SELECT COUNT(*) FROM (SELECT sector FROM jobs GROUP BY sector HAVING COUNT(*) < 5000)"),
    ("Which industry pays the best on average?", f"SELECT industry FROM jobs GROUP BY industry ORDER BY AVG({MID}) DESC LIMIT 1"),
    ("Which sector has the most companies?", "SELECT sector FROM jobs GROUP BY sector ORDER BY COUNT(DISTINCT company) DESC LIMIT 1"),
    ("What is the third most common job title in Brazil?", "SELECT job_title FROM jobs WHERE country = 'Brazil' GROUP BY job_title ORDER BY COUNT(*) DESC LIMIT 1 OFFSET 2"),
    ("What is the second highest paying job title by average salary?", f"SELECT job_title FROM jobs GROUP BY job_title ORDER BY AVG({MID}) DESC LIMIT 1 OFFSET 1"),
    ("Which state is home to the most company head offices, ignoring unknown states?", "SELECT company_state FROM jobs WHERE company_state != 'Unknown' GROUP BY company_state ORDER BY COUNT(DISTINCT company) DESC LIMIT 1"),
    ("What percentage of Healthcare sector jobs need an MBA?", "SELECT 100.0 * SUM(qualification = 'MBA') / COUNT(*) FROM jobs WHERE sector = 'Healthcare'"),
]
HARD = [
    ("How many companies have never posted a PhD internship in India?", "SELECT COUNT(*) FROM (SELECT company FROM jobs EXCEPT SELECT company FROM jobs WHERE country = 'India' AND qualification = 'PhD' AND work_type = 'Intern')"),
    ("How many countries have an average salary above the overall average salary?", f"SELECT COUNT(*) FROM (SELECT country FROM jobs GROUP BY country HAVING AVG({MID}) > (SELECT AVG({MID}) FROM jobs))"),
    ("What is the most common job title in each work type?", "SELECT work_type, job_title FROM (SELECT work_type, job_title, ROW_NUMBER() OVER (PARTITION BY work_type ORDER BY COUNT(*) DESC) AS r FROM jobs GROUP BY work_type, job_title) WHERE r = 1"),
    ("For each qualification, which country has the most jobs?", "SELECT qualification, country FROM (SELECT qualification, country, ROW_NUMBER() OVER (PARTITION BY qualification ORDER BY COUNT(*) DESC) AS r FROM jobs GROUP BY qualification, country) WHERE r = 1"),
    ("Which companies were in the top 100 by listings in both 2022 and 2023?", "SELECT company FROM (SELECT company FROM jobs WHERE posting_date LIKE '2022%' GROUP BY company ORDER BY COUNT(*) DESC LIMIT 100) INTERSECT SELECT company FROM (SELECT company FROM jobs WHERE posting_date LIKE '2023%' GROUP BY company ORDER BY COUNT(*) DESC LIMIT 100)"),
    ("How many jobs pay more than the average salary in their own country?", f"SELECT COUNT(*) FROM jobs j JOIN (SELECT country, AVG({MID}) AS a FROM jobs GROUP BY country) c ON j.country = c.country WHERE (j.salary_min + j.salary_max) / 2.0 > c.a"),
    ("Which job portals had more listings in 2022 than in 2023?", "SELECT job_portal FROM jobs GROUP BY job_portal HAVING SUM(posting_date LIKE '2022%') > SUM(posting_date LIKE '2023%')"),
    ("What is the difference between the number of male-only and female-only jobs?", "SELECT SUM(gender_preference = 'Male') - SUM(gender_preference = 'Female') FROM jobs"),
    ("How many companies posted every work type in Iceland?", "SELECT COUNT(*) FROM (SELECT company FROM jobs WHERE country = 'Iceland' GROUP BY company HAVING COUNT(DISTINCT work_type) = 5)"),
    ("What is the average salary across the jobs of the 10 companies with the most listings?", f"SELECT AVG({MID}) FROM jobs WHERE company IN (SELECT company FROM jobs GROUP BY company ORDER BY COUNT(*) DESC LIMIT 10)"),
    ("How many companies hire a Data Scientist in France but not in Germany?", "SELECT COUNT(*) FROM (SELECT company FROM jobs WHERE job_title = 'Data Scientist' AND country = 'France' EXCEPT SELECT company FROM jobs WHERE job_title = 'Data Scientist' AND country = 'Germany')"),
    ("How many companies hire a Web Developer in both Spain and Portugal?", "SELECT COUNT(*) FROM (SELECT company FROM jobs WHERE job_title = 'Web Developer' AND country = 'Spain' INTERSECT SELECT company FROM jobs WHERE job_title = 'Web Developer' AND country = 'Portugal')"),
    ("By how much did the number of postings change from January 2022 to January 2023?", "SELECT SUM(posting_date LIKE '2023-01%') - SUM(posting_date LIKE '2022-01%') FROM jobs"),
    ("Which month had the biggest rise in postings compared with the month before?", "SELECT m FROM (SELECT m, n - LAG(n) OVER (ORDER BY m) AS d FROM (SELECT substr(posting_date, 1, 7) AS m, COUNT(*) AS n FROM jobs GROUP BY 1)) ORDER BY d DESC LIMIT 1"),
    ("How many cities have more jobs than New Delhi?", "SELECT COUNT(*) FROM (SELECT city FROM jobs GROUP BY city HAVING COUNT(*) > (SELECT COUNT(*) FROM jobs WHERE city = 'New Delhi'))"),
    ("What is the average salary in the country with the most jobs?", f"SELECT AVG({MID}) FROM jobs WHERE country = (SELECT country FROM jobs GROUP BY country ORDER BY COUNT(*) DESC LIMIT 1)"),
    ("How many companies have more than 1850 listings but an average salary below the overall average?", f"SELECT COUNT(*) FROM (SELECT company FROM jobs GROUP BY company HAVING COUNT(*) > 1850 AND AVG({MID}) < (SELECT AVG({MID}) FROM jobs))"),
    ("For each work type, what percentage of its jobs are in India?", "SELECT work_type, 100.0 * SUM(country = 'India') / COUNT(*) FROM jobs GROUP BY work_type"),
    ("What percentage of Data Scientist jobs mention machine learning in the skills?", "SELECT 100.0 * SUM(skills LIKE '%machine learning%') / COUNT(*) FROM jobs WHERE job_title = 'Data Scientist'"),
    ("Which sectors have a higher average company size than the Retail sector?", "SELECT sector FROM jobs GROUP BY sector HAVING AVG(company_size) > (SELECT AVG(company_size) FROM jobs WHERE sector = 'Retail')"),
]
# Other answers that are just as right.
ALSO_CORRECT = {
    "Which month of 2022 had the fewest postings?": "SELECT substr(posting_date, 6, 2) FROM jobs WHERE posting_date LIKE '2022%' GROUP BY 1 ORDER BY COUNT(*) LIMIT 1",
}
TESTS = [
    {"level": level, "question": q, "sql": s}
    for level, group in (("easy", EASY), ("medium", MEDIUM), ("hard", HARD))
    for q, s in group
]
