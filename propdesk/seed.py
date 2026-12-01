"""Deterministic synthetic transaction data for the PropDesk demo."""

import argparse
import calendar
import csv
import json
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import delete

from . import create_app
from .config import get_as_of
from .extensions import db
from .models import (Enquiry, Lease, Payment, Property, PropertyPhoto, RentCharge,
                     Requirement, StageEvent, Tenant, Transaction)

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
STAGES = ("Enquiry", "Visit", "Offer", "Agreement", "Closed")


def _enquiry_rows(property_rows, requirement_rows):
    """Generate enquiries and their immutable stage history using seed 42."""
    rng = random.Random(42)
    as_of = get_as_of()
    requirements = [row for row in requirement_rows]
    properties = [row for row in property_rows]
    by_type = {
        kind: [row for row in properties if row["transaction_type"] == kind]
        for kind in ("sale", "rent")
    }
    rows, events = [], []
    sources = ("Walk-in", "Referral", "Website", "Social Media", "Newspaper")
    start = date(2025, 1, 1)
    end = date(2026, 11, 30)
    day_count = (end - start).days + 1
    for index in range(1, 601):
        created_day = start + timedelta(days=rng.randrange(day_count))
        created_at = datetime.combine(created_day, time()) + timedelta(seconds=rng.randrange(86400))
        linked_property = rng.random() < .70
        kind = rng.choice(("sale", "rent"))
        if linked_property:
            prop = rng.choice(by_type[kind])
            property_code, requirement_code = prop["code"], None
            ask = prop["asking_price"] if kind == "sale" else prop["asking_rent"]
        else:
            req = rng.choice(requirements)
            kind = req["transaction_type"]
            property_code, requirement_code = None, req["code"]
            # Requirements have no asking amount. Use an existing generated
            # property's asking amount for that requirement's transaction type.
            reference = rng.choice(by_type[kind])
            ask = reference["asking_price"] if kind == "sale" else reference["asking_rent"]
        budget = int(round(ask * rng.uniform(.6, 1.3)))
        response_hours = rng.expovariate(1 / 8)
        source = rng.choice(sources)
        ratio = min(1.3, max(.6, budget / ask))
        logit = (-2.4 + 3.0 * (ratio - .9)
                 + .5 * (source == "Referral") + .3 * (source == "Walk-in")
                 - .04 * min(response_hours, 48) + rng.gauss(0, .7))
        probability = 1 / (1 + np.exp(-logit))
        recent_cutoff = as_of - timedelta(days=30)
        is_recent = recent_cutoff <= created_day < as_of
        if is_recent:
            outcome, reached = "Open", rng.randrange(4)
        elif rng.random() < probability:
            outcome, reached = "Won", 4
        else:
            outcome = "Lost"
            reached = rng.choices(range(4), weights=(40, 30, 20, 10), k=1)[0]
        code = f"LEAD-{index:03d}"
        current_time = created_at
        from_stage = None
        for stage_index in range(reached + 1):
            if stage_index:
                current_time += timedelta(seconds=rng.expovariate(1 / 6) * 86400)
            stage = STAGES[stage_index]
            events.append(dict(enquiry_code=code, from_stage=from_stage,
                               to_stage=stage, changed_at=current_time))
            from_stage = stage
        stage = STAGES[reached]
        rows.append(dict(code=code, property_code=property_code,
                         requirement_code=requirement_code, source=source,
                         budget=budget, stage=stage, outcome=outcome,
                         created_at=created_at,
                         closed_at=current_time if outcome in ("Won", "Lost") else None,
                         first_response_hours=response_hours))
    return rows, events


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
    for row in requirements:
        row["status"] = "Active"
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


def _rent_rows(property_rows):
    """Build deterministic tenant, lease, charge, and payment records."""
    as_of = get_as_of()
    rng = random.Random(42)
    rent_properties = [row for row in property_rows if row["transaction_type"] == "rent"]
    let_properties = [row for row in rent_properties if row["status"] == "Let"]
    available_properties = [row for row in rent_properties if row["status"] == "Available"]
    due_days = (1, 5, 7, 10)
    tenants = [{"ref": f"TEN-{i:03d}"} for i in range(1, 45)]
    leases, charges, payments = [], [], []
    # 26 reliable, 4 late, 2 partial, then 4 delinquent active leases.
    profiles = ["reliable"] * 26 + ["late"] * 4 + ["partial"] * 2 + ["delinquent"] * 4
    # Three leases end within 60 days of the default as-of date.
    active_starts = [date(2026, 1, 31)] * 3
    active_starts += [date(2025, 6, 1) + timedelta(days=30 * (i % 16)) for i in range(33)]

    def months_between(start, end):
        year, month = start.year, start.month
        while (year, month) <= (end.year, end.month):
            yield year, month
            month += 1
            if month == 13:
                year, month = year + 1, 1

    for i, prop in enumerate(let_properties):
        start = active_starts[i]
        # Keep generated dates valid if AS_OF_DATE is overridden.
        end = start.replace(year=start.year + 1) - timedelta(days=1)
        due_day = due_days[i % len(due_days)]
        code = f"LEASE-{i + 1:03d}"
        leases.append(dict(code=code, property_code=prop["code"], tenant_ref=tenants[i]["ref"],
                           monthly_rent=prop["asking_rent"], deposit=prop["asking_rent"] * 2,
                           start_date=start, end_date=end, due_day=due_day, status="Active"))
        for year, month in months_between(start, end):
            due = date(year, month, due_day)
            charge = dict(lease_code=code, due_date=due, amount_due=prop["asking_rent"])
            charges.append(charge)
            if due > as_of:
                continue
            profile = profiles[i]
            if profile == "delinquent" and due >= as_of - timedelta(days=95):
                continue
            if profile == "partial" and due < as_of and month % 2 == 0:
                pay_date = min(as_of, due + timedelta(days=rng.randint(1, 5)))
                payments.append(dict(lease_code=code, due_date=due,
                                     amount=max(1, prop["asking_rent"] * rng.randint(40, 80) // 100), paid_on=pay_date))
            else:
                delay = rng.randint(0, 5) if profile == "reliable" else (rng.randint(8, 25) if profile == "late" else 0)
                paid_on = due + timedelta(days=delay)
                if paid_on <= as_of:
                    payments.append(dict(lease_code=code, due_date=due, amount=prop["asking_rent"], paid_on=paid_on))

    for i, prop in enumerate(available_properties[:8]):
        end = date(2026, 5, 31) - timedelta(days=30 * i)
        start = end.replace(year=end.year - 1) + timedelta(days=1)
        due_day = due_days[(i + 1) % len(due_days)]
        code = f"LEASE-{36 + i + 1:03d}"
        tenant_index = 36 + i
        leases.append(dict(code=code, property_code=prop["code"], tenant_ref=tenants[tenant_index]["ref"],
                           monthly_rent=prop["asking_rent"], deposit=prop["asking_rent"] * 2,
                           start_date=start, end_date=end, due_day=due_day, status="Expired"))
        for year, month in months_between(start, end):
            due = date(year, month, due_day)
            charges.append(dict(lease_code=code, due_date=due, amount_due=prop["asking_rent"]))
            payments.append(dict(lease_code=code, due_date=due, amount=prop["asking_rent"], paid_on=min(as_of, due + timedelta(days=3))))
    return tenants, leases, charges, payments


def seed_database(app=None):
    app = app or create_app()
    rows = _transaction_rows()
    property_rows, photo_rows, requirement_rows = _property_and_requirement_rows()
    enquiry_rows, stage_event_rows = _enquiry_rows(property_rows, requirement_rows)
    tenant_rows, lease_rows, charge_rows, payment_rows = _rent_rows(property_rows)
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
        db.session.flush()
        requirement_by_code = {row.code: row for row in Requirement.query.all()}
        enquiry_models = [Enquiry(
            code=row["code"],
            property_id=by_code[row["property_code"]].id if row["property_code"] else None,
            requirement_id=requirement_by_code[row["requirement_code"]].id if row["requirement_code"] else None,
            source=row["source"], budget=row["budget"], stage=row["stage"],
            outcome=row["outcome"], created_at=row["created_at"],
            closed_at=row["closed_at"], first_response_hours=row["first_response_hours"],
        ) for row in enquiry_rows]
        db.session.add_all(enquiry_models)
        db.session.flush()
        enquiry_by_code = {row.code: row for row in enquiry_models}
        db.session.add_all(StageEvent(
            enquiry_id=enquiry_by_code[row["enquiry_code"]].id,
            from_stage=row["from_stage"], to_stage=row["to_stage"],
            changed_at=row["changed_at"],
        ) for row in stage_event_rows)
        tenant_models = [Tenant(**row) for row in tenant_rows]
        db.session.add_all(tenant_models)
        db.session.flush()
        tenant_by_ref = {tenant.ref: tenant for tenant in tenant_models}
        lease_models = [Lease(code=row["code"], property_id=by_code[row["property_code"]].id,
                              tenant_id=tenant_by_ref[row["tenant_ref"]].id,
                              monthly_rent=row["monthly_rent"], deposit=row["deposit"],
                              start_date=row["start_date"], end_date=row["end_date"],
                              due_day=row["due_day"], status=row["status"])
                        for row in lease_rows]
        db.session.add_all(lease_models)
        db.session.flush()
        lease_by_code = {lease.code: lease for lease in lease_models}
        charge_models = [RentCharge(lease_id=lease_by_code[row["lease_code"]].id,
                                    due_date=row["due_date"], amount_due=row["amount_due"])
                         for row in charge_rows]
        db.session.add_all(charge_models)
        db.session.flush()
        charge_by_key = {(lease.code, charge.due_date): charge
                         for lease in lease_models for charge in lease.rent_charges}
        db.session.add_all(Payment(charge_id=charge_by_key[(row["lease_code"], row["due_date"])].id,
                                   amount=row["amount"], paid_on=row["paid_on"])
                           for row in payment_rows)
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
                              ("requirements.csv", requirement_rows), ("tenants.csv", tenant_rows),
                              ("leases.csv", lease_rows), ("rent_charges.csv", charge_rows),
                              ("payments.csv", payment_rows), ("enquiries.csv", enquiry_rows),
                              ("stage_events.csv", stage_event_rows)):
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
             "deal_date_range": ["2024-01-01", "2026-11-30"], "days_on_market": "clip(round(gamma(shape=3, scale=14)),7,150); multiply Canal View days by 1.5", "rounding_rupees": {"sale": 1000, "rent": 500},
             "enquiries": {"count": 600, "sources": ["Walk-in", "Referral", "Website", "Social Media", "Newspaper"],
                           "budget_for_requirement_link": "reference asking amount selected from generated properties of the same transaction type, multiplied by Uniform(0.6,1.3)",
                           "hidden_conversion_rule": "Section 6.3 logit and sigmoid; fixed seed 42"},
             "rentals": {"tenants": 44, "active_leases": 36, "expired_leases": 8,
                         "active_payment_profiles": {"reliable": 26, "late": 4, "partial": 2, "delinquent": 4},
                         "charges": "one per lease month, due on lease due_day", "as_of_date": get_as_of().isoformat()}}
    (output / "ground_truth.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    return rows


def print_report():
    """Print table counts and the requested rental/enquiry summary metrics."""
    from .models import Enquiry, Property, RentCharge

    app = create_app()
    with app.app_context():
        for table in db.metadata.sorted_tables:
            count = db.session.execute(db.select(db.func.count()).select_from(table)).scalar_one()
            print(f"{table.name}: {count}")
        rent_props = Property.query.filter_by(transaction_type="rent").all()
        eligible = [p for p in rent_props if p.status in ("Available", "Under Offer", "Let")]
        vacant = sum(p.status in ("Available", "Under Offer") for p in eligible)
        vacancy = 100 * vacant / len(eligible) if eligible else None
        print(f"Vacancy rate: {vacancy:.2f}%" if vacancy is not None else "Vacancy rate: not available")
        buckets = {"1-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
        as_of = get_as_of()
        for charge in RentCharge.query.all():
            outstanding = max(0, charge.amount_due - sum(p.amount for p in charge.payments))
            if charge.due_date >= as_of or outstanding <= 0:
                continue
            days = (as_of - charge.due_date).days
            bucket = "1-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"
            buckets[bucket] += 1
        for bucket, count in buckets.items():
            print(f"Overdue charges {bucket}: {count}")
        for outcome in ("Won", "Lost", "Open"):
            print(f"{outcome} enquiries: {Enquiry.query.filter_by(outcome=outcome).count()}")
        from .matching import match_requirement
        requirements = Requirement.query.order_by(Requirement.code).all()
        properties = Property.query.order_by(Property.code).all()
        counts = [len(match_requirement(req, properties)) for req in requirements]
        print(f"Requirements with a matching property: {sum(count > 0 for count in counts)} / {len(counts)}")
        print(f"Requirements with no matching property: {sum(count == 0 for count in counts)} / {len(counts)}")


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
        print_report()


if __name__ == "__main__":
    main()
