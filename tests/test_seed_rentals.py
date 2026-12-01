from collections import Counter, defaultdict
from datetime import date

from propdesk.config import get_as_of
from propdesk.seed import _property_and_requirement_rows, _rent_rows


def test_rental_seed_structure_and_independent_ageing_guarantees():
    properties, _, _ = _property_and_requirement_rows()
    tenants, leases, charges, payments = _rent_rows(properties)
    as_of = get_as_of()

    assert len(tenants) == 44
    active = [lease for lease in leases if lease["status"] == "Active"]
    expired = [lease for lease in leases if lease["status"] == "Expired"]
    assert len(active) == 36
    assert len(expired) == 8
    active_by_property = Counter(lease["property_code"] for lease in active)
    for prop in properties:
        if prop["transaction_type"] == "rent" and prop["status"] == "Let":
            assert active_by_property[prop["code"]] == 1
    assert all(lease["end_date"] < as_of for lease in expired)
    assert all(lease["property_code"] in {p["code"] for p in properties
                                           if p["transaction_type"] == "rent" and p["status"] == "Available"}
               for lease in expired)
    assert sum(0 <= (lease["end_date"] - as_of).days <= 60 for lease in active) >= 3
    assert all(payment["paid_on"] <= as_of for payment in payments)
    assert len({(charge["lease_code"], charge["due_date"]) for charge in charges}) == len(charges)

    paid_by_charge = defaultdict(int)
    for payment in payments:
        paid_by_charge[(payment["lease_code"], payment["due_date"])] += payment["amount"]
    overdue_days = []
    partial = 0
    for charge in charges:
        paid = paid_by_charge[(charge["lease_code"], charge["due_date"])]
        if 0 < paid < charge["amount_due"]:
            partial += 1
        if charge["due_date"] < as_of and paid < charge["amount_due"]:
            overdue_days.append((as_of - charge["due_date"]).days)
    buckets = {
        "1-30": lambda days: 1 <= days <= 30,
        "31-60": lambda days: 31 <= days <= 60,
        "61-90": lambda days: 61 <= days <= 90,
        "90+": lambda days: days >= 91,
    }
    assert all(sum(test(days) for days in overdue_days) >= 2 for test in buckets.values())
    assert partial >= 5

    # Expired charges are settled in full, including any charges dated at the end of the lease.
    for lease in expired:
        for charge in charges:
            if charge["lease_code"] == lease["code"]:
                assert paid_by_charge[(lease["code"], charge["due_date"])] == charge["amount_due"]
