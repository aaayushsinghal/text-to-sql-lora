"""24 questions about repeated counting and names, locked before those checks were written.

About half are controls, where a plain count, an ID or repeated rows are correct.
"""

import random

from join_questions import save

RENT = "loans l JOIN members m ON l.member_id = m.member_id JOIN books b ON l.book_id = b.book_id JOIN authors a ON b.author_id = a.author_id"
LIBRARY = [
    ("How many members from Bhopal borrowed a History book?", f"SELECT COUNT(DISTINCT m.member_id) FROM {RENT} WHERE m.town = 'Bhopal' AND b.genre = 'History'"),
    ("Which members borrowed a Poetry book?", f"SELECT DISTINCT m.full_name FROM {RENT} WHERE b.genre = 'Poetry'"),
    ("Which books have never been borrowed?", "SELECT title FROM books WHERE book_id NOT IN (SELECT book_id FROM loans)"),
    ("How many authors had a book borrowed in March 2025?", f"SELECT COUNT(DISTINCT a.author_id) FROM {RENT} WHERE l.borrowed_on LIKE '2025-03%'"),
    ("Which author was borrowed the most?", f"SELECT a.author_name FROM {RENT} GROUP BY a.author_id ORDER BY COUNT(*) DESC LIMIT 1"),
    ("How many books were returned late at least once?", "SELECT COUNT(DISTINCT book_id) FROM loans WHERE days_late > 0"),
    ("How many loans were for Science books?", f"SELECT COUNT(*) FROM {RENT} WHERE b.genre = 'Science'"),
    ("Give the member IDs of everyone who borrowed more than 6 times", "SELECT member_id FROM loans GROUP BY member_id HAVING COUNT(*) > 6"),
    ("How many books did each author write? Show the author names.", "SELECT a.author_name, COUNT(*) FROM books b JOIN authors a ON b.author_id = a.author_id GROUP BY a.author_id"),
    ("How many members are there in each town?", "SELECT town, COUNT(*) FROM members GROUP BY town"),
    ("List the borrowing date and days late of every loan by Member 5", f"SELECT l.borrowed_on, l.days_late FROM {RENT} WHERE m.full_name = 'Member 5'"),
    ("How many Science books does the library have?", "SELECT COUNT(*) FROM books WHERE genre = 'Science'"),
]
FIX = "jobs_done j JOIN mechanics k ON j.mechanic_id = k.id JOIN cars c ON j.car_id = c.id"
GARAGE = [
    ("How many cars were repaired by mechanics from the Paint team?", f"SELECT COUNT(DISTINCT c.id) FROM {FIX} WHERE k.team = 'Paint'"),
    ("Which mechanics worked on a Honda?", f"SELECT DISTINCT k.name FROM {FIX} WHERE c.brand = 'Honda'"),
    ("Which mechanic earned the garage the most money?", f"SELECT k.name FROM {FIX} GROUP BY k.id ORDER BY SUM(j.bill) DESC LIMIT 1"),
    ("Which mechanics have not done any job?", "SELECT name FROM mechanics WHERE id NOT IN (SELECT mechanic_id FROM jobs_done)"),
    ("How many mechanics worked on a Tata car?", f"SELECT COUNT(DISTINCT k.id) FROM {FIX} WHERE c.brand = 'Tata'"),
    ("Which cars had a bill above 9000? Give the number plates.", f"SELECT DISTINCT c.plate FROM {FIX} WHERE j.bill > 9000"),
    ("How many car brands has the Engine team worked on?", f"SELECT COUNT(DISTINCT c.brand) FROM {FIX} WHERE k.team = 'Engine'"),
    ("How many jobs were done on Honda cars?", f"SELECT COUNT(*) FROM {FIX} WHERE c.brand = 'Honda'"),
    ("What is the average bill for each car brand?", f"SELECT c.brand, AVG(j.bill) FROM {FIX} GROUP BY c.brand"),
    ("Show the bill of every job done by Mechanic 3", f"SELECT j.bill FROM {FIX} WHERE k.name = 'Mechanic 3'"),
    ("What is the ID of the car with the highest total bill?", "SELECT car_id FROM jobs_done GROUP BY car_id ORDER BY SUM(bill) DESC LIMIT 1"),
    ("How many cars are older than 2015?", "SELECT COUNT(*) FROM cars WHERE model_year < 2015"),
]


def build_library(path):
    r = random.Random(71)
    save(path, {
        "authors": ("author_id INTEGER, author_name TEXT, country TEXT", [(i, f"Author {i}", r.choice(["India", "UK", "Kenya"])) for i in range(1, 16)]),
        "books": ("book_id INTEGER, title TEXT, author_id INTEGER, genre TEXT", [(i, f"Book {i}", r.randint(1, 15), r.choice(["History", "Science", "Poetry", "Crime"])) for i in range(1, 51)]),
        "members": ("member_id INTEGER, full_name TEXT, town TEXT", [(i, f"Member {i}", r.choice(["Bhopal", "Mysore", "Ranchi"])) for i in range(1, 61)]),
        "loans": ("loan_id INTEGER, book_id INTEGER, member_id INTEGER, borrowed_on TEXT, days_late INTEGER", [(i, min(r.randint(1, 46), r.randint(1, 46)), r.randint(1, 55), f"2025-{r.randint(1, 8):02d}-{r.randint(1, 28):02d}", max(0, r.randint(-30, 20))) for i in range(1, 251)]),
    })


def build_garage(path):
    r = random.Random(72)
    save(path, {
        "mechanics": ("id INTEGER, name TEXT, team TEXT", [(i, f"Mechanic {i}", r.choice(["Paint", "Engine", "Tyres"])) for i in range(1, 15)]),
        "cars": ("id INTEGER, plate TEXT, brand TEXT, model_year INTEGER", [(i, f"MH-{2000 + i}", r.choice(["Honda", "Tata", "Kia", "Ford"]), r.randint(2005, 2024)) for i in range(1, 46)]),
        "jobs_done": ("id INTEGER, car_id INTEGER, mechanic_id INTEGER, done_on TEXT, bill INTEGER", [(i, r.randint(1, 45), r.randint(1, 12), f"2025-{r.randint(1, 9):02d}-{r.randint(1, 28):02d}", r.randint(300, 12000)) for i in range(1, 201)]),
    })
