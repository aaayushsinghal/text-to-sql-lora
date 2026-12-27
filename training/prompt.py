"""The one prompt used for training, testing and asking questions."""

SYSTEM = "You write SQLite queries. Use only the given tables. Reply with one SELECT query and nothing else."

# The exact table description the LoRA was trained on. Only training and testing use this copy:
# ask.py reads the structure from the database itself (see schema.py).
JOBS_SCHEMA = """jobs(job_id INTEGER, job_title TEXT, role TEXT, company TEXT, sector TEXT, industry TEXT, country TEXT, city TEXT, latitude REAL, longitude REAL, work_type TEXT, qualification TEXT, min_experience INTEGER, max_experience INTEGER, salary_min INTEGER, salary_max INTEGER, company_size INTEGER, posting_date TEXT, gender_preference TEXT, job_portal TEXT, contact_person TEXT, contact_phone TEXT, company_city TEXT, company_state TEXT, company_zip TEXT, company_website TEXT, company_ticker TEXT, company_ceo TEXT, benefits TEXT, skills TEXT, responsibilities TEXT, job_description TEXT)
Notes:
- "salary" alone means (salary_min + salary_max) / 2.0. Salaries are yearly US dollars, experience is in years.
- posting_date looks like 2022-04-24. country and city are where the job is; company_city and company_state are the head office.
- work_type: Intern, Temporary, Full-Time, Contract, Part-Time
- qualification: BA, BBA, BCA, B.Com, B.Tech, M.Com, M.Tech, MBA, MCA, PhD
- gender_preference: Male, Female, Both
- Missing company details are 'Unknown'."""


def messages(question, schema=JOBS_SCHEMA, previous=None):
    """previous is (wrong SQL, what was wrong with it) when the model gets a second try."""
    first = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Tables:\n{schema}\n\nQuestion: {question.strip()}"},
    ]
    if previous is None:
        return first
    sql, problem = previous
    return first + [
        {"role": "assistant", "content": sql},
        {"role": "user", "content": f"That SQL is wrong. {problem} Write the corrected query for the same question."},
    ]


def encode(tokenizer, question, schema=JOBS_SCHEMA, previous=None):
    text = tokenizer.apply_chat_template(
        messages(question, schema, previous), add_generation_prompt=True, enable_thinking=False, tokenize=False
    )
    return tokenizer.encode(text, add_special_tokens=False)
