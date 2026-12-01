"""Pricing evaluation and indicative prediction page."""
import json
from pathlib import Path

from flask import Blueprint, render_template, request

from ..extensions import db
from ..models import Property, Transaction
from ..pricing import ols_summary, predict_one

pricing_bp = Blueprint("pricing", __name__)
RESULTS_PATH = Path(__file__).resolve().parents[2] / "docs" / "model_results.json"
PROPERTY_TYPES = ("Apartment", "Builder Floor", "House")
FURNISHING = ("Unfurnished", "Semi-furnished", "Furnished")


def _results():
    try:
        return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sale": {"status": "insufficient_data", "mae": {}, "rmse": {}, "mape": {}},
                "rent": {"status": "insufficient_data", "mae": {}, "rmse": {}, "mape": {}}}


@pricing_bp.route("/pricing", methods=["GET", "POST"])
def index():
    results = _results()
    properties = Property.query.order_by(Property.code).all()
    prediction = error = None
    selected = {}
    if request.method == "POST":
        code = request.form.get("property_code", "").strip()
        prop = Property.query.filter_by(code=code).first() if code else None
        if code and prop is None:
            error = "Choose an existing property from the list."
        if prop:
            kind = prop.transaction_type
            selected = {"property_code": prop.code, "transaction_type": kind, "area_sqft": prop.area_sqft,
                        "bedrooms": prop.bedrooms, "bathrooms": prop.bathrooms, "age_years": prop.age_years,
                        "locality": prop.locality, "property_type": prop.property_type, "furnishing": prop.furnishing}
        else:
            kind = request.form.get("transaction_type", "sale")
            selected = dict(request.form)
        try:
            if kind not in ("sale", "rent"):
                raise ValueError("Choose sale or rent.")
            if not prop:
                area = int(request.form.get("area_sqft", ""))
                bedrooms = int(request.form.get("bedrooms", ""))
                bathrooms = int(request.form.get("bathrooms", ""))
                age_raw = request.form.get("age_years", "").strip()
                age = int(age_raw) if age_raw else None
                locality = request.form.get("locality", "").strip()
                property_type = request.form.get("property_type", "")
                furnishing = request.form.get("furnishing", "")
                if area <= 0 or bedrooms < 1 or bathrooms < 1 or (age is not None and age < 0):
                    raise ValueError("Area must be positive; bedrooms and bathrooms at least 1; age cannot be negative.")
                if not locality or property_type not in PROPERTY_TYPES or furnishing not in FURNISHING:
                    raise ValueError("Enter a locality and choose a valid property type and furnishing.")
                features = {"transaction_type": kind, "area_sqft": area, "bedrooms": bedrooms,
                            "bathrooms": bathrooms, "age_years": age, "locality": locality,
                            "property_type": property_type, "furnishing": furnishing}
            else:
                features = {key: selected[key] for key in ("transaction_type", "area_sqft", "bedrooms", "bathrooms",
                            "age_years", "locality", "property_type", "furnishing")}
            sample_count = Transaction.query.filter_by(transaction_type=kind).count()
            if sample_count < 60:
                prediction = {"ridge_estimate": None, "baseline_estimate": None, "fallback": True,
                              "mae": {}, "n_train": int(sample_count * .8), "n_test": sample_count - int(sample_count * .8),
                              "label": "Indicative estimate, not a valuation."}
            else:
                prediction = predict_one(features)
            prediction["transaction_type"] = kind
        except (ValueError, TypeError) as exc:
            error = str(exc) if str(exc) else "Enter valid whole-number property fields."

    charts = {}
    for kind, result in results.items():
        actual_count = Transaction.query.filter_by(transaction_type=kind).count()
        if actual_count < 60:
            result = {"status": "insufficient_data", "n_train": int(actual_count * .8),
                      "n_test": actual_count - int(actual_count * .8), "split_date": None,
                      "mae": {}, "rmse": {}, "mape": {}, "locality_rows": [], "ols": {"coefficients": []}}
            results[kind] = result
        result["ols"] = ols_summary(kind) if result.get("status") == "ok" else {"coefficients": []}
        baseline = {row["id"]: row for row in result.get("baseline_predictions", [])}
        result["locality_rows"] = [
            {"locality": locality, **scores,
             "fallback": any(baseline.get(row["id"], {}).get("fallback", False)
                             for row in result.get("test_predictions", []) if row["locality"] == locality)}
            for locality, scores in result.get("per_locality", {}).items()
        ]
        preds = result.get("test_predictions", [])
        charts[kind] = {"actual": [r["actual"] for r in preds], "ridge": [r["ridge"] for r in preds],
                        "errors": [r["ridge"] - r["actual"] for r in preds]}
    return render_template("pricing/index.html", title="Pricing", active="Pricing", results=results,
                           charts=charts, properties=properties, prediction=prediction,
                           selected=selected, error=error)
