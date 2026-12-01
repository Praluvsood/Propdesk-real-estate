"""Enquiry-time lead scores using only information available when a lead arrives."""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .models import Enquiry

FEATURES = ("source", "budget_ratio", "first_response_hours", "transaction_type", "property_type")
FORBIDDEN_FEATURES = ("stage", "outcome", "closed_at", "visits", "stage_events")
NUMERIC_FEATURES = ("budget_ratio", "first_response_hours")
CATEGORICAL_FEATURES = ("source", "transaction_type", "property_type")


def _row(enquiry: Enquiry) -> dict:
    prop = enquiry.property
    transaction_type = prop.transaction_type if prop else (enquiry.requirement.transaction_type if enquiry.requirement else "Unknown")
    property_type = prop.property_type if prop else (enquiry.requirement.property_type if enquiry.requirement and enquiry.requirement.property_type else "Unknown")
    asking = (prop.asking_price if prop.transaction_type == "sale" else prop.asking_rent) if prop else None
    ratio = enquiry.budget / asking if enquiry.budget is not None and asking else np.nan
    return {
        "source": enquiry.source,
        "budget_ratio": float(np.clip(ratio, 0.6, 1.3)) if pd.notna(ratio) else np.nan,
        "first_response_hours": min(enquiry.first_response_hours, 48) if enquiry.first_response_hours is not None else np.nan,
        "transaction_type": transaction_type,
        "property_type": property_type,
    }


def _dataset(enquiries: Iterable[Enquiry]) -> pd.DataFrame:
    rows = []
    for enquiry in enquiries:
        row = _row(enquiry)
        row.update(id=enquiry.id, created_at=enquiry.created_at, label=(1 if enquiry.outcome == "Won" else 0) if enquiry.outcome in ("Won", "Lost") else np.nan)
        rows.append(row)
    return pd.DataFrame(rows, columns=[*FEATURES, "id", "created_at", "label"])


def _pipeline() -> Pipeline:
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median", add_indicator=False)), ("scale", StandardScaler())])
    categorical = Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("encode", OneHotEncoder(handle_unknown="ignore"))])
    prep = ColumnTransformer([("numeric", numeric, list(NUMERIC_FEATURES)), ("categorical", categorical, list(CATEGORICAL_FEATURES))])
    return Pipeline([("features", prep), ("model", LogisticRegression(max_iter=1000))])


def _rule_score(row: dict) -> float:
    """Transparent deterministic approximation based on the simulated input signals."""
    score = 0.35
    if pd.notna(row["budget_ratio"]):
        score += 0.35 * (float(row["budget_ratio"]) - 0.9)
    if row["source"] == "Referral":
        score += 0.07
    elif row["source"] == "Walk-in":
        score += 0.04
    if pd.notna(row["first_response_hours"]):
        score -= 0.004 * float(row["first_response_hours"])
    return float(np.clip(score, 0.05, 0.95))


def _factor_rows(model: Pipeline | None) -> list[dict]:
    if model is None:
        return [
            {"factor": "Budget relative to asking amount", "association": "Higher ratios tend to raise the fallback score"},
            {"factor": "First response time", "association": "Longer times tend to lower the fallback score"},
            {"factor": "Enquiry source", "association": "Source is used as a simulated-rule signal"},
        ]
    prep = model.named_steps["features"]
    coef = model.named_steps["model"].coef_[0]
    names = prep.get_feature_names_out()
    grouped = {}
    for name, value in zip(names, coef):
        raw = name.split("__", 1)[-1]
        feature = next((f for f in FEATURES if raw == f or raw.startswith(f + "_") or raw.startswith(f + "=")), raw)
        grouped[feature] = grouped.get(feature, 0.0) + abs(float(value))
    labels = {"budget_ratio": "Budget relative to asking amount", "first_response_hours": "First response time", "source": "Enquiry source", "transaction_type": "Transaction type", "property_type": "Property type"}
    ranked = sorted(grouped, key=lambda f: (-grouped[f], f))[:3]
    return [{"factor": labels.get(f, f), "association": "Associated with a higher score"} for f in ranked]


def evaluate(enquiries: Iterable[Enquiry]) -> dict:
    """Fit/evaluate on the chronological labelled cohort and score all supplied enquiries."""
    rows = _dataset(enquiries)
    labelled = rows[rows["label"].notna()].sort_values(["created_at", "id"], kind="stable").reset_index(drop=True)
    won = int(labelled["label"].sum()) if len(labelled) else 0
    lost = len(labelled) - won
    use_ml = won >= 30 and lost >= 30 and len(labelled) >= 2
    split = int(np.floor(0.8 * len(labelled)))
    model = None
    test = labelled.iloc[split:]
    metrics = {"accuracy": None, "roc_auc": None, "base_rate_accuracy": None}
    if use_ml and split > 0 and labelled.iloc[:split]["label"].nunique() == 2:
        model = _pipeline()
        model.fit(labelled.iloc[:split][list(FEATURES)], labelled.iloc[:split]["label"].astype(int))
        if len(test):
            test_prob = model.predict_proba(test[list(FEATURES)])[:, 1]
            predictions = (test_prob >= 0.5).astype(int)
            metrics["accuracy"] = float(accuracy_score(test["label"], predictions))
            if test["label"].nunique() == 2:
                metrics["roc_auc"] = float(roc_auc_score(test["label"], test_prob))
            rate = float(test["label"].mean()) if len(test) else 0.0
            metrics["base_rate_accuracy"] = float(max(rate, 1 - rate))
    mode = "Machine-learning score" if model is not None else "Rule-based fallback"
    all_scores = []
    for enquiry in rows.to_dict("records"):
        x = pd.DataFrame([{f: enquiry[f] for f in FEATURES}])
        probability = float(model.predict_proba(x)[0, 1]) if model is not None else _rule_score(enquiry)
        all_scores.append({"id": int(enquiry["id"]), "probability": float(np.clip(probability, 0, 1)), "score": int(round(np.clip(probability, 0, 1) * 100)), "factors": _factor_rows(model)})
    return {"mode": mode, "status": "machine_learning" if model else "rule_based_fallback", "features": list(FEATURES), "scores": all_scores, "metrics": metrics, "n_labelled": len(labelled), "n_train": split if model else 0, "n_test": len(test) if model else 0, "won": won, "lost": lost, "factors": _factor_rows(model)}


def score_enquiry(enquiry: Enquiry, enquiries: Iterable[Enquiry] | None = None) -> dict:
    """Return one stable score, fitting against the supplied cohort (or database cohort)."""
    cohort = list(enquiries) if enquiries is not None else Enquiry.query.order_by(Enquiry.created_at, Enquiry.id).all()
    result = evaluate(cohort)
    return next((item for item in result["scores"] if item["id"] == enquiry.id), {"id": enquiry.id, "probability": _rule_score(_row(enquiry)), "score": round(_rule_score(_row(enquiry)) * 100), "factors": result["factors"]})
