"""30 multi-table questions, locked before the link finder and the retry step were written.

The two made-up databases don't declare how their tables link. The clinic uses names such as
patient_id -> patients.id, and the bus company uses the same name on both sides.
"""

import random
import sqlite3
from pathlib import Path

VISIT = "visits v JOIN doctors d ON v.doctor_id = d.id JOIN patients p ON v.patient_id = p.id"
DOSE = f"{VISIT} JOIN prescriptions r ON r.visit_id = v.id JOIN medicines m ON r.medicine_id = m.id"
CLINIC = [
    ("Which doctor had the most visits?", f"SELECT d.name FROM {VISIT} GROUP BY d.id ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Which patients have never visited?", "SELECT name FROM patients WHERE id NOT IN (SELECT patient_id FROM visits)"),
    ("Which medicines were never prescribed?", "SELECT name FROM medicines WHERE id NOT IN (SELECT medicine_id FROM prescriptions)"),
    ("What is the total fee earned by each department?", f"SELECT d.department, SUM(v.fee) FROM {VISIT} GROUP BY d.department"),
    ("Which medicine was prescribed in the largest total number of tablets?", f"SELECT m.name FROM {DOSE} GROUP BY m.id ORDER BY SUM(r.tablets) DESC LIMIT 1"),
    ("How many different patients did each doctor see? Show the doctor names.", f"SELECT d.name, COUNT(DISTINCT p.id) FROM {VISIT} GROUP BY d.id"),
    ("Which doctors prescribed Ibuprofen?", f"SELECT DISTINCT d.name FROM {DOSE} WHERE m.name = 'Ibuprofen'"),
    ("How many patients from Surat visited a Cardiology doctor?", f"SELECT COUNT(DISTINCT p.id) FROM {VISIT} WHERE p.city = 'Surat' AND d.department = 'Cardiology'"),
    ("Which patient spent the most on medicines, counting tablets times price per tablet?", f"SELECT p.name FROM {DOSE} GROUP BY p.id ORDER BY SUM(r.tablets * m.price_per_tablet) DESC LIMIT 1"),
    ("How many visits ended without a prescription?", "SELECT COUNT(*) FROM visits WHERE id NOT IN (SELECT visit_id FROM prescriptions)"),
    ("What is the average fee paid by patients born after 1990?", f"SELECT AVG(v.fee) FROM {VISIT} WHERE p.birth_year > 1990"),
    ("Which patients saw doctors from at least 3 different departments?", f"SELECT p.name FROM {VISIT} GROUP BY p.id HAVING COUNT(DISTINCT d.department) >= 3"),
    ("How many tablets of each medicine went to patients from Pune?", f"SELECT m.name, SUM(r.tablets) FROM {DOSE} WHERE p.city = 'Pune' GROUP BY m.id"),
    ("Show every doctor with their number of visits, including doctors with none", "SELECT d.name, COUNT(v.id) FROM doctors d LEFT JOIN visits v ON v.doctor_id = d.id GROUP BY d.id"),
    ("In each department, which doctor earned the most in fees?", f"SELECT department, name FROM (SELECT d.department, d.name, ROW_NUMBER() OVER (PARTITION BY d.department ORDER BY SUM(v.fee) DESC) AS r FROM {VISIT} GROUP BY d.id) WHERE r = 1"),
]
TRIP = "trips t JOIN buses b ON t.bus_id = b.bus_id JOIN routes r ON t.route_id = r.route_id JOIN drivers d ON t.driver_id = d.driver_id"
TICKET = f"tickets k JOIN trips t ON k.trip_id = t.trip_id JOIN buses b ON t.bus_id = b.bus_id JOIN routes r ON t.route_id = r.route_id JOIN drivers d ON t.driver_id = d.driver_id"
BUSES = [
    ("Which driver drove the most trips?", f"SELECT d.driver_name FROM {TRIP} GROUP BY d.driver_id ORDER BY COUNT(*) DESC LIMIT 1"),
    ("Which drivers have never driven a trip?", "SELECT driver_name FROM drivers WHERE driver_id NOT IN (SELECT driver_id FROM trips)"),
    ("Which route earned the most from tickets? Give its start and end city.", f"SELECT r.start_city, r.end_city FROM {TICKET} GROUP BY r.route_id ORDER BY SUM(k.price) DESC LIMIT 1"),
    ("How much ticket money did each driver bring in? Show the driver names.", f"SELECT d.driver_name, SUM(k.price) FROM {TICKET} GROUP BY d.driver_id"),
    ("What is the average ticket price on electric buses?", f"SELECT AVG(k.price) FROM {TICKET} WHERE b.fuel = 'Electric'"),
    ("How many kilometres did each bus drive in total? Show the plate numbers.", f"SELECT b.plate, SUM(r.distance_km) FROM {TRIP} GROUP BY b.bus_id"),
    ("Which buses were never used?", "SELECT plate FROM buses WHERE bus_id NOT IN (SELECT bus_id FROM trips)"),
    ("How many tickets were sold for trips that start in Delhi?", f"SELECT COUNT(*) FROM {TICKET} WHERE r.start_city = 'Delhi'"),
    ("How many trips sold no tickets at all?", "SELECT COUNT(*) FROM trips WHERE trip_id NOT IN (SELECT trip_id FROM tickets)"),
    ("Which drivers have driven both Diesel and Electric buses?", f"SELECT d.driver_name FROM {TRIP} WHERE b.fuel IN ('Diesel', 'Electric') GROUP BY d.driver_id HAVING COUNT(DISTINCT b.fuel) = 2"),
    ("What is the average number of tickets per trip for each fuel type, counting only trips that sold tickets?", f"SELECT fuel, AVG(n) FROM (SELECT b.fuel, COUNT(*) AS n FROM {TICKET} GROUP BY t.trip_id) GROUP BY fuel"),
    ("How many trips were late by more than 30 minutes on routes longer than 500 km?", f"SELECT COUNT(*) FROM {TRIP} WHERE t.late_minutes > 30 AND r.distance_km > 500"),
    ("Which drivers have driven at least 5 different routes?", f"SELECT d.driver_name FROM {TRIP} GROUP BY d.driver_id HAVING COUNT(DISTINCT t.route_id) >= 5"),
    ("What percentage of tickets were sold for diesel buses?", f"SELECT 100.0 * SUM(b.fuel = 'Diesel') / COUNT(*) FROM {TICKET}"),
    ("For each start city, how many different drivers have driven from there?", f"SELECT r.start_city, COUNT(DISTINCT t.driver_id) FROM {TRIP} GROUP BY r.start_city"),
]


def save(path, tables):
    Path(path).unlink(missing_ok=True)
    con = sqlite3.connect(path)
    for name, (columns, rows) in tables.items():
        con.execute(f"CREATE TABLE {name}({columns})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(rows[0]))})", rows)
    con.commit()
    con.close()


def build_clinic(path):
    r = random.Random(31)
    doctors = [(i, f"Dr {i}", r.choice(["Cardiology", "Skin", "Dental", "Eye"])) for i in range(1, 15)]
    patients = [(i, f"Patient {i}", r.choice(["Surat", "Pune", "Kochi"]), r.randint(1945, 2015)) for i in range(1, 71)]
    names = ["Ibuprofen", "Paracetamol", "Cetirizine", "Amoxicillin", "Vitamin D", "Aspirin", "Insulin", "Zinc"]
    medicines = [(i, n, round(r.uniform(1, 40), 2)) for i, n in enumerate(names, 1)]
    visits = [(i, r.randint(1, 62), min(r.randint(1, 12), r.randint(1, 12)), f"2025-{r.randint(1, 9):02d}-{r.randint(1, 28):02d}", r.randint(200, 1500)) for i in range(1, 221)]
    prescriptions = [(i, r.randint(1, 220), r.randint(1, 6), r.randint(3, 60)) for i in range(1, 181)]
    save(path, {
        "doctors": ("id INTEGER, name TEXT, department TEXT", doctors),
        "patients": ("id INTEGER, name TEXT, city TEXT, birth_year INTEGER", patients),
        "medicines": ("id INTEGER, name TEXT, price_per_tablet REAL", medicines),
        "visits": ("id INTEGER, patient_id INTEGER, doctor_id INTEGER, visited_on TEXT, fee INTEGER", visits),
        "prescriptions": ("id INTEGER, visit_id INTEGER, medicine_id INTEGER, tablets INTEGER", prescriptions),
    })


def build_buses(path):
    r = random.Random(47)
    cities = ["Delhi", "Agra", "Jaipur", "Lucknow"]
    routes = [(i, r.choice(cities), f"City {i}", r.randint(80, 1200)) for i in range(1, 13)]
    buses = [(i, f"DL-{1000 + i}", r.choice(["Diesel", "Electric", "CNG"]), r.choice([30, 40, 50])) for i in range(1, 21)]
    drivers = [(i, f"Driver {i}", r.randint(1998, 2024)) for i in range(1, 26)]
    trips = [(i, r.randint(1, 12), r.randint(1, 17), min(r.randint(1, 22), r.randint(1, 22)), f"2025-{r.randint(1, 6):02d}-{r.randint(1, 28):02d}", max(0, r.randint(-40, 90))) for i in range(1, 181)]
    tickets = [(i, r.randint(1, 170), f"Seat {r.randint(1, 50)}", r.randint(150, 1800)) for i in range(1, 701)]
    save(path, {
        "routes": ("route_id INTEGER, start_city TEXT, end_city TEXT, distance_km INTEGER", routes),
        "buses": ("bus_id INTEGER, plate TEXT, fuel TEXT, seats INTEGER", buses),
        "drivers": ("driver_id INTEGER, driver_name TEXT, joined_year INTEGER", drivers),
        "trips": ("trip_id INTEGER, route_id INTEGER, bus_id INTEGER, driver_id INTEGER, trip_date TEXT, late_minutes INTEGER", trips),
        "tickets": ("ticket_id INTEGER, trip_id INTEGER, seat TEXT, price INTEGER", tickets),
    })
