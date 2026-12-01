from datetime import date, timedelta

import numpy as np

from propdesk import pricing


def _rows(n=80):
    rows = []
    for i in range(n):
        rows.append({"id": i + 1, "deal_date": (date(2024, 1, 1) + timedelta(days=i * 10)).isoformat(),
                     "area_sqft": 700 + i, "bedrooms": 2 + i % 2, "bathrooms": 1 + i % 2,
                     "age_years": None if i % 20 == 0 else i % 25, "locality": "A" if i < n - 1 else "Unseen",
                     "property_type": "Apartment", "furnishing": "Unfurnished",
                     "final_amount": (700 + i) * (5000 + i * 3)})
    return rows


def test_t1_chronological_split_ids_disjoint_and_dates_ordered():
    result = pricing._evaluate_rows(_rows())
    assert set(result["train_ids"]).isdisjoint(result["test_ids"])
    dates = {row["id"]: date.fromisoformat(row["deal_date"]) for row in _rows()}
    assert max(dates[i] for i in result["train_ids"]) <= min(dates[i] for i in result["test_ids"])


def test_t2_test_amount_changes_do_not_change_baseline_medians():
    rows = _rows()
    baseline = pricing._evaluate_rows(rows)["baseline_predictions"]
    changed = [dict(row, final_amount=(10**12 if i >= 64 else row["final_amount"])) for i, row in enumerate(rows)]
    assert pricing._evaluate_rows(changed)["baseline_predictions"] == baseline


def test_t5_unseen_locality_uses_global_train_median_and_fallback():
    result = pricing._evaluate_rows(_rows())
    prediction = next(p for p in result["baseline_predictions"] if p["fallback"])
    train = _rows()[:64]
    expected = float(np.median([r["final_amount"] / r["area_sqft"] for r in train])) * _rows()[-1]["area_sqft"]
    assert prediction["fallback"] is True
    assert prediction["prediction"] == expected


def test_t6_predictions_are_finite_and_positive():
    result = pricing._evaluate_rows(_rows())
    for row in result["test_predictions"]:
        assert all(np.isfinite(row[key]) and row[key] > 0 for key in ("actual", "ridge", "forest"))
    assert all(np.isfinite(row["prediction"]) and row["prediction"] > 0 for row in result["baseline_predictions"])


def test_t7_same_data_gives_identical_metrics():
    assert pricing._evaluate_rows(_rows())["mae"] == pricing._evaluate_rows(_rows())["mae"]


def test_t8_insufficient_data_has_no_metrics():
    result = pricing._evaluate_rows(_rows(59))
    assert result["status"] == "insufficient_data"
    assert result["mae"] == result["rmse"] == result["mape"] == {}


def test_t9_mape_hand_example():
    assert pricing.mape([100, 200], [110, 180]) == 10.0


def test_t10_predict_one_returns_both_estimates_and_label(monkeypatch):
    rows = _rows()
    monkeypatch.setattr(pricing, "_rows", lambda kind: rows)
    monkeypatch.setattr(pricing, "evaluate", lambda kind: pricing._evaluate_rows(rows))
    features = {"transaction_type": "sale", "area_sqft": 900, "bedrooms": 2, "bathrooms": 1,
                "age_years": 5, "locality": "A", "property_type": "Apartment", "furnishing": "Unfurnished"}
    estimate = pricing.predict_one(features)
    assert estimate["ridge_estimate"] > 0
    assert estimate["baseline_estimate"] > 0
    assert estimate["label"] == "Indicative estimate, not a valuation."
