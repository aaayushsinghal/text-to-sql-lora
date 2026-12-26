import platform
import sqlite3
import sys

print("Project: Text-to-SQL LoRA")
print("Python version:", sys.version.split()[0])
print("Operating System:", platform.system())
print("architecture:", platform.machine())
print("SQLite version:", sqlite3.sqlite_version)
print("Environment setup successful!")
