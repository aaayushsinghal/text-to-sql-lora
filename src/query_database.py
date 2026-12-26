import sqlite3

connection = sqlite3.connect("data/company.db")
cursor = connection.cursor()

# Query 1: Retrieve all employees

cursor.execute("SELECT * FROM employees")
employees = cursor.fetchall()

print("\nAll employees:")

for employee in employees:
    print(employee)


# Query 2: Filter employees by salary

cursor.execute(
    """
    SELECT name, salary
    FROM employees
    WHERE salary > ?
    ORDER BY salary DESC
""",
    (75000,),
)

high_salary_employees = cursor.fetchall()

print("\nEmployees earning more than 75000:")

for employee in high_salary_employees:
    print(employee)


# Query 3: Count employees

cursor.execute("SELECT COUNT(*) FROM employees")
total_employees = cursor.fetchone()[0]

print("\nTotal employees:", total_employees)


# Query 4: Calculate average salary

cursor.execute("SELECT AVG(salary) FROM employees")
average_salary = cursor.fetchone()[0]

print("\nAverage salary:", average_salary)

connection.close()
