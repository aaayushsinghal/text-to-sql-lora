import json
import sqlite3
from pathlib import Path

# Locate the dataset

dataset_path = Path("data/raw/spider")
train_path = dataset_path / "train_spider.json"

# Load training records

with open(train_path, "r", encoding="utf-8") as file:
    train_data = json.load(file)

# Select the first record

record = train_data[0]

db_id = record["db_id"]
question = record["question"]
sql_query = record["query"]

# Automatically construct the database path

db_path = dataset_path / "database" / db_id / f"{db_id}.sqlite"

print("Database ID:", db_id)
print("Question:", question)
print("SQL Query:", sql_query)
print("Database Path:", db_path)

# Check whether the database exists

if not db_path.is_file():
    raise FileNotFoundError(f"Database not found: {db_path}")

# Connect to the database in read-only mode

connection = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)

cursor = connection.cursor()

# Execute the reference SQL query

try:
    cursor.execute(sql_query)
    results = cursor.fetchall()

    print("\nQuery Results:")

    for row in results:
        print(row)

finally:
    connection.close()
