"""Deterministic synthetic transaction data for the PropDesk demo."""

import argparse
import calendar
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import delete

from . import create_app
from .extensions import db
from .models import Property, PropertyPhoto, Requirement, Transaction

LOCALITIES = {
    "Rose Enclave": (8200, 24), "Lotus Gardens": (7600, 22),
    "Royal Avenue": (9400, 27), "Metro Heights": (6800, 19),
    "Sunrise Colony": (5600, 16), "Orchid Park": (6200, 17),
    "Silver Oaks": (5000, 14), "Canal View": (4600, 13),
}
PROPERTY_TYPES = ("Apartment", "Builder Floor", "House")
FURNISHINGS = ("Unfurnished", "Semi-furnished", "Furnished")
TYPE_MULT = {"sale": (1.00, 1.06, 1.15), "rent": (1.00, 1.04, 1.10)}
FURN_MULT = {"sale": (1.00, 1.03, 1.06), "rent": (1.00, 1.10, 1.22)}


def _noise_free_value(kind, locality, area, prop_type, furnishing, age, month_index):
    """Return the integer rupee value before transaction noise and outliers."""
    idx_type = PROPERTY_TYPES.index(prop_type)
    idx_furn = FURNISHINGS.index(furnishing)
    base_sale, base_rent = LOCALITIES[locality]
    if kind == "sale":
        value = base_sale * area * TYPE_MULT[kind][idx_type] * FURN_MULT[kind][idx_furn]
        value *= max(.75, 1 - .007 * age) * 1.004**month_index
        quantum = 1000
    else:
        value = base_rent * area * TYPE_MULT[kind][idx_type] * FURN_MULT[kind][idx_furn]
        value *= max(.85, 1 - .004 * age) * 1.003**month_index
        quantum = 500
    return max(quantum, int(round(value / quantum) * quantum))


def _property_and_requirement_rows():
    py_rng = random.Random(4206)
    rng = np.random.default_rng(4206)
    properties, photos = [], []
    status_sets = {
        "sale": ["Available"] * 40 + ["Under Offer"] * 8 + ["Sold"] * 8 + ["Withdrawn"] * 4,
        "rent": ["Let"] * 36 + ["Available"] * 14 + ["Under Offer"] * 4 + ["Withdrawn"] * 6,
    }
    next_code = 1
    for kind in ("sale", "rent"):
        statuses = status_sets[kind][:]
        py_rng.shuffle(statuses)
        available_rents = [i for i, status in enumerate(statuses) if kind == "rent" and status == "Available"]
        december = set(available_rents[:4])
        affordable_two_bed = set(available_rents[4:6])
        for index, status in enumerate(statuses):
            bedrooms = int(rng.choice([1, 2, 3, 4], p=[.15, .40, .35, .10]))
            area = int(np.clip(round(350 + 330 * bedrooms + rng.normal(0, 70)), 350, 3000))
            bathrooms = max(1, bedrooms - py_rng.choice([0, 1]))
            age = py_rng.randint(0, 25)
            prop_type, furnishing = py_rng.choice(PROPERTY_TYPES), py_rng.choice(FURNISHINGS)
            locality = py_rng.choice(list(LOCALITIES))
            month_index = py_rng.randrange(35)
            value = _noise_free_value("sale", locality, area, prop_type, furnishing, age, month_index)
            if kind == "sale":
                asking_price = int(round(value * py_rng.uniform(1.00, 1.10) / 1000) * 1000)
                asking_rent = None
            else:
                asking_price = None
                asking_rent = _noise_free_value("rent", locality, area, prop_type, furnishing, age, month_index)
                if index in affordable_two_bed:
                    bedrooms, area = 2, 1010
                    value = _noise_free_value(kind, locality, area, prop_type, furnishing, age, month_index)
                    value = _noise_free_value("sale", locality, area, prop_type, furnishing, age, month_index)
                    asking_rent = min(25_000, _noise_free_value("rent", locality, area, prop_type, furnishing, age, month_index))
                if index in december:
                    # Guarantee available and affordable in the demo's as-of month.
                    available_from = date(2026, 12, 1) + timedelta(days=index % 20)
                else:
                    available_from = date(2026, 11, 1) + timedelta(days=index % 30)
            listed_on = date(2024, 1, 1) + timedelta(days=py_rng.randrange(1050))
            if kind == "sale" or index not in december:
                available_from = listed_on + timedelta(days=py_rng.randrange(0, 60))
            code = f"PROP-{next_code:03d}"
            row = dict(code=code, transaction_type=kind, property_type=prop_type,
                       bedrooms=bedrooms, bathrooms=bathrooms, area_sqft=area,
                       locality=locality, furnishing=furnishing, age_years=age,
                       asking_price=asking_price, asking_rent=asking_rent,
                       market_value_estimate=value, status=status, listed_on=listed_on,
                       available_from=available_from, description=None, description_status="none")
            properties.append(row)
            for photo_no in range(1, py_rng.randint(1, 3) + 1):
                photos.append(dict(property_code=code, url=f"/placeholder/{code}/{photo_no}.svg", sort_order=photo_no))
            next_code += 1

    requirements = []
    for i in range(1, 101):
        kind = "sale" if i <= 60 else "rent"
        # 35 broad requirements have a high likelihood of available matches.
        if i <= 35:
            requirements.append(dict(code=f"REQ-{i:03d}", transaction_type=kind,
                property_type=None, locality=None, bedrooms_min=None, bedrooms_max=None,
                area_min=None, area_max=None, budget_min=None, budget_max=None,
                needed_by=None, created_on=date(2026, 1, 1) + timedelta(days=i)))
        elif i <= 40:
            requirements.append(dict(code=f"REQ-{i:03d}", transaction_type=kind,
                property_type="House", locality="Canal View", bedrooms_min=4, bedrooms_max=4,
                area_min=2500, area_max=2600, budget_min=1, budget_max=2,
                needed_by=date(2026, 1, 1), created_on=date(2026, 1, 1) + timedelta(days=i)))
        else:
            prop = properties[(i * 13) % len(properties)]
            requirements.append(dict(code=f"REQ-{i:03d}", transaction_type=kind,
                property_type=prop["property_type"], locality=prop["locality"],
                bedrooms_min=max(1, prop["bedrooms"] - 1), bedrooms_max=prop["bedrooms"] + 1,
                area_min=max(1, prop["area_sqft"] - 300), area_max=prop["area_sqft"] + 300,
                budget_min=None, budget_max=None, needed_by=None,
                created_on=date(2026, 1, 1) + timedelta(days=i)))
    return properties, photos, requirements


def _transaction_rows():
    py_rng = random.Random(42)
    rng = np.random.default_rng(42)
    rows = []
    # Canal View's deliberately small sample is fixed; remaining slots are sampled elsewhere.
    for kind in ("sale", "rent"):
        localities = ["Canal View"] * 10
        localities += py_rng.choices(list(LOCALITIES)[:-1], k=390)
        py_rng.shuffle(localities)
        for locality in localities:
            bedrooms = int(rng.choice([1, 2, 3, 4], p=[.15, .40, .35, .10]))
            area = int(np.clip(round(350 + 330 * bedrooms + rng.normal(0, 70)), 350, 3000))
            bathrooms = max(1, bedrooms - py_rng.choice([0, 1]))
            age = py_rng.randint(0, 25)
            prop_type = py_rng.choice(PROPERTY_TYPES)
            furnishing = py_rng.choice(FURNISHINGS)
            month_index = py_rng.randrange(35)
            year, month = 2024 + month_index // 12, month_index % 12 + 1
            deal_date = date(year, month, py_rng.randint(1, calendar.monthrange(year, month)[1]))
            base_sale, base_rent = LOCALITIES[locality]
            idx_type = PROPERTY_TYPES.index(prop_type)
            idx_furn = FURNISHINGS.index(furnishing)
            if kind == "sale":
                value = (base_sale * area * TYPE_MULT[kind][idx_type] * FURN_MULT[kind][idx_furn]
                         * max(.75, 1 - .007 * age) * 1.004**month_index * rng.lognormal(0, .07))
                quantum = 1000
            else:
                value = (base_rent * area * TYPE_MULT[kind][idx_type] * FURN_MULT[kind][idx_furn]
                         * max(.85, 1 - .004 * age) * 1.003**month_index * rng.lognormal(0, .09))
                quantum = 500
            listed_days = int(np.clip(round(rng.gamma(3, 14)), 7, 150))
            if locality == "Canal View":
                listed_days = round(listed_days * 1.5)
            rows.append(dict(transaction_type=kind, property_type=prop_type, locality=locality,
                             bedrooms=bedrooms, bathrooms=bathrooms, area_sqft=area,
                             furnishing=furnishing, age_years=age, raw_amount=value,
                             deal_date=deal_date, listed_on=deal_date-timedelta(days=listed_days),
                             quantum=quantum))
    # Select exactly 2% of the 800 deals, then exactly 3% of ages for reproducible shares.
    outlier_indices = set(py_rng.sample(range(800), 16))
    for i in outlier_indices:
        rows[i]["raw_amount"] *= py_rng.choice((1.35, .70))
    for i in py_rng.sample(range(800), 24):
        rows[i]["age_years"] = None
    for i, row in enumerate(rows, 1):
        q = row.pop("quantum")
        row["final_amount"] = int(round(row.pop("raw_amount") / q) * q)
        row["code"] = f"TXN-{i:03d}"
        row["_outlier"] = i - 1 in outlier_indices
    return rows


def seed_database():
    app = create_app()
    rows = _transaction_rows()
    property_rows, photo_rows, requirement_rows = _property_and_requirement_rows()
    with app.app_context():
        db.drop_all()
        db.create_all()
        db.session.execute(delete(Transaction))
        db.session.add_all(Transaction(**{k: v for k, v in row.items() if not k.startswith("_")}) for row in rows)
        properties = [Property(**row) for row in property_rows]
        db.session.add_all(properties)
        db.session.flush()
        by_code = {prop.code: prop for prop in properties}
        db.session.add_all(PropertyPhoto(property_id=by_code[row["property_code"]].id,
                                         url=row["url"], sort_order=row["sort_order"])
                           for row in photo_rows)
        db.session.add_all(Requirement(**row) for row in requirement_rows)
        db.session.commit()
    output = Path(__file__).resolve().parent.parent / "data" / "synthetic"
    output.mkdir(parents=True, exist_ok=True)
    fields = ["code", "transaction_type", "property_type", "locality", "bedrooms", "bathrooms",
              "area_sqft", "furnishing", "age_years", "final_amount", "listed_on", "deal_date"]
    with (output / "transactions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: v for k, v in {**row, "listed_on": row["listed_on"].isoformat(), "deal_date": row["deal_date"].isoformat()}.items() if k in fields})
    for filename, records in (("properties.csv", property_rows), ("property_photos.csv", photo_rows),
                              ("requirements.csv", requirement_rows)):
        with (output / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(records[0]))
            writer.writeheader()
            for record in records:
                writer.writerow({key: value.isoformat() if isinstance(value, date) else value
                                 for key, value in record.items()})
    truth = {"seed": 42, "localities": {k: {"sale_rs_sqft": v[0], "rent_rs_sqft_month": v[1]} for k, v in LOCALITIES.items()},
             "bedroom_probabilities": {"1": .15, "2": .40, "3": .35, "4": .10},
             "area_sqft": {"formula": "round(350 + 330*bedrooms + Normal(0,70))", "clip": [350, 3000]},
             "sale_multipliers": {"type": {k:v for k,v in zip(PROPERTY_TYPES, TYPE_MULT["sale"])}, "furnishing": {k:v for k,v in zip(FURNISHINGS,FURN_MULT["sale"])}, "age": "max(0.75, 1 - 0.007*age)", "monthly_growth": 1.004, "noise": "lognormal(0, 0.07)"},
             "rent_multipliers": {"type": {k:v for k,v in zip(PROPERTY_TYPES, TYPE_MULT["rent"])}, "furnishing": {k:v for k,v in zip(FURNISHINGS,FURN_MULT["rent"])}, "age": "max(0.85, 1 - 0.004*age)", "monthly_growth": 1.003, "noise": "lognormal(0, 0.09)"},
             "outliers": {"share": .02, "multipliers": [1.35, .70]}, "missing_age_share": .03,
             "counts": {"sale": 400, "rent": 400, "Canal View sale": 10, "Canal View rent": 10},
             "deal_date_range": ["2024-01-01", "2026-11-30"], "days_on_market": "clip(round(gamma(shape=3, scale=14)),7,150); multiply Canal View days by 1.5", "rounding_rupees": {"sale": 1000, "rent": 500}}
    (output / "ground_truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--reset", action="store_true")
    group.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.reset:
        rows = seed_database()
        print(f"Rebuilt database with {len(rows)} transactions.")
    else:
        app = create_app()
        with app.app_context():
            print(f"Transactions: {db.session.query(Transaction).count()}")


if __name__ == "__main__":
    main()
