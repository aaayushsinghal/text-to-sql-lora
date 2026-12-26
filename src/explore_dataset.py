import json
from pathlib import Path

# Locate the dataset

dataset_path = Path("data/raw/spider")

train_path = dataset_path / "train_spider.json"
dev_path = dataset_path / "dev.json"

# Load training data

with open(train_path, "r", encoding="utf-8") as file:
    train_data = json.load(file)

# Load development data

with open(dev_path, "r", encoding="utf-8") as file:
    dev_data = json.load(file)

# Understand dataset size

print("Training records:", len(train_data))
print("Development records:", len(dev_data))

# Explore the first training record

first_record = train_data[0]

print("\nDataset type:", type(train_data))
print("Record type:", type(first_record))
print("Available fields:", list(first_record.keys()))

# Extract important information

print("\nDatabase ID:", first_record["db_id"])
print("Question:", first_record["question"])
print("SQL Query:", first_record["query"])

# Count unique databases

train_databases = {record["db_id"] for record in train_data}
dev_databases = {record["db_id"] for record in dev_data}

print("\nUnique training databases:", len(train_databases))
print("Unique development databases:", len(dev_databases))

print("Overlapping databases:", len(train_databases & dev_databases))
