import sqlite3

connection = sqlite3.connect("data/company.db")
cursor = connection.cursor()

cursor.execute("PRAGMA foreign_keys = ON")

departments = [(101, "Engineering"), (102, "Sales"), (103, "Marketing")]

employees = [
    (1, "Rahul", 80000, 101),
    (2, "Aman", 55000, 102),
    (3, "Priya", 90000, 101),
    (4, "Riya", 60000, 103),
    (5, "Karan", 75000, 101),
]

cursor.executemany(
    """
    INSERT INTO departments (department_id, department_name)
    VALUES (?, ?)
    ON CONFLICT(department_id) DO NOTHING
""",
    departments,
)

cursor.executemany(
    """
    INSERT INTO employees (employee_id, name, salary, department_id)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(employee_id) DO NOTHING
""",
    employees,
)

connection.commit()

print("Records inserted successfully!")

connection.close()
