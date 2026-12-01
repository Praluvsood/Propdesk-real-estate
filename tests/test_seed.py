from collections import Counter

from propdesk.seed import _transaction_rows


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
