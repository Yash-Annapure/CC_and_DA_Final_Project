"""Generate a synthetic fitness-profile CSV for the dashboard demo dataset."""

import csv
import random
from datetime import date, timedelta

ROWS = 2000
SEED = 42

FIRST = ["Anna", "Ben", "Chloe", "Daniel", "Elif", "Felix", "Grace", "Hugo", "Isha",
         "Jonas", "Kira", "Leon", "Maya", "Noah", "Olivia", "Priya", "Rafael", "Sara",
         "Tom", "Yuki"]
LAST = ["Schmidt", "Patel", "Novak", "Rossi", "Kim", "Weber", "Garcia", "Silva",
        "Meyer", "Khan", "Larsen", "Costa"]
LEVELS = ["Beginner", "Intermediate", "Advanced"]
GOALS = ["Weight Loss", "Muscle Gain", "Endurance", "Flexibility", "General Fitness"]
PREFERENCES = ["Gym", "HIIT", "Yoga", "Running", "Swimming", "Cycling"]
LIMITATIONS = ["None", "None", "None", "Knee pain", "Back pain", "Asthma",
               "Joint stiffness", "Shoulder discomfort"]

random.seed(SEED)
today = date(2026, 12, 7)

with open("dummy_users.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["name", "age", "date_of_birth", "fitness_level", "goals",
                     "preferences", "limitations"])
    for _ in range(ROWS):
        age = random.randint(18, 75)
        dob = today - timedelta(days=age * 365 + random.randint(0, 364))
        writer.writerow([
            f"{random.choice(FIRST)} {random.choice(LAST)}",
            age,
            dob.isoformat(),
            random.choices(LEVELS, weights=[5, 3, 2])[0],
            random.choice(GOALS),
            random.choice(PREFERENCES),
            random.choice(LIMITATIONS),
        ])

print(f"Wrote {ROWS} rows to dummy_users.csv")
