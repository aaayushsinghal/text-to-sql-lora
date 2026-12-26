import sqlite3

connection = sqlite3.connect("data/company.db")
cursor = connection.cursor()

# Query 1: Employees with their department names

cursor.execute("""
    SELECT employees.name,
           employees.salary,
           departments.department_name
    FROM employees
    INNER JOIN departments
    ON employees.department_id = departments.department_id
    ORDER BY employees.employee_id
""")

records = cursor.fetchall()

print("\nEmployees with department names:")

for record in records:
    print(record)


# Query 2: Engineering employees earning more than 75000

cursor.execute(
    """
    SELECT e.name, e.salary, d.department_name
    FROM employees AS e
    INNER JOIN departments AS d
    ON e.department_id = d.department_id
    WHERE d.department_name = ?
    AND e.salary > ?
    ORDER BY e.salary DESC
""",
    ("Engineering", 75000),
)

filtered_records = cursor.fetchall()

print("\nEngineering employees earning more than 75000:")

for record in filtered_records:
    print(record)

connection.close()
