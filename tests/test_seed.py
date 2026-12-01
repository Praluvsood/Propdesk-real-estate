from collections import Counter

from datetime import date

from propdesk.seed import _property_and_requirement_rows, _transaction_rows


def test_transaction_generator_counts_and_canal_view_quota():
    rows = _transaction_rows()
    counts = Counter(row["transaction_type"] for row in rows)
    assert counts == {"sale": 400, "rent": 400}
    canal = Counter(row["transaction_type"] for row in rows if row["locality"] == "Canal View")
    assert canal == {"sale": 10, "rent": 10}


def test_generator_is_deterministic_and_amounts_are_positive():
    assert _transaction_rows() == _transaction_rows()
    assert all(row["final_amount"] > 0 for row in _transaction_rows())


def test_generator_quality_constraints():
    rows = _transaction_rows()
    outlier_count = sum(row["_outlier"] for row in rows)
    for row in rows:
        if row["transaction_type"] == "sale":
            rate = row["final_amount"] / row["area_sqft"]
            assert 3000 <= rate <= 14000
        else:
            rate = row["final_amount"] / row["area_sqft"]
    assert .01 <= outlier_count / len(rows) <= .03
    assert .015 <= sum(row["age_years"] is None for row in rows) / len(rows) <= .045
    from datetime import date
    assert all(date(2024, 1, 1) <= row["deal_date"] <= date(2026, 11, 30) for row in rows)


def test_property_and_requirement_generator_structure():
    properties, photos, requirements = _property_and_requirement_rows()
    assert len(properties) == 120
    assert len(requirements) == 100
    assert sum(row["transaction_type"] == "sale" for row in properties) == 60
    assert sum(row["transaction_type"] == "rent" for row in properties) == 60
    expected = {"Available": 40, "Under Offer": 8, "Sold": 8, "Withdrawn": 4}
    assert {s: sum(p["transaction_type"] == "sale" and p["status"] == s for p in properties)
            for s in expected} == expected
    expected_rent = {"Let": 36, "Available": 14, "Under Offer": 4, "Withdrawn": 6}
    assert {s: sum(p["transaction_type"] == "rent" and p["status"] == s for p in properties)
            for s in expected_rent} == expected_rent
    # Independent vacancy recomputation: eligible excludes Withdrawn; vacant includes Available and Under Offer.
    rent_eligible = [p for p in properties if p["transaction_type"] == "rent" and p["status"] != "Withdrawn"]
    rent_vacant = [p for p in rent_eligible if p["status"] in ("Available", "Under Offer")]
    assert len(rent_vacant) == 18 and len(rent_eligible) == 54
    december_available = [p for p in properties if p["transaction_type"] == "rent"
                          and p["status"] == "Available" and date(2026, 12, 1) <= p["available_from"] <= date(2026, 12, 31)]
    assert len(december_available) >= 4
    assert sum(p["bedrooms"] == 2 and p["asking_rent"] <= 25_000 for p in december_available) >= 2
    assert all(p["asking_price"] >= p["market_value_estimate"] for p in properties
               if p["transaction_type"] == "sale")
    assert len({p["code"] for p in properties}) == 120
    assert len({r["code"] for r in requirements}) == 100
    assert len(photos) >= 120
    assert all(photo["url"].startswith(f"/placeholder/{photo['property_code']}/") and photo["url"].endswith(".svg") for photo in photos)
    assert sum(r["transaction_type"] == "sale" for r in requirements) == 60
    assert sum(r["transaction_type"] == "rent" for r in requirements) == 40


def test_seeded_requirements_have_expected_match_coverage():
    from types import SimpleNamespace
    from propdesk.matching import match_requirement
    properties, _, requirements = _property_and_requirement_rows()
    property_models = [SimpleNamespace(**row) for row in properties]
    counts = [len(match_requirement(SimpleNamespace(**req), property_models)) for req in requirements]
    assert sum(count > 0 for count in counts) >= 30
    assert sum(count == 0 for count in counts) >= 5
