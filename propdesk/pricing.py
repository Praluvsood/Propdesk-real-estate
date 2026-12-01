"""Chronological pricing evaluation for synthetic completed transactions."""
import json
from math import exp, log, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from . import create_app
from .extensions import db
from .models import Transaction

NUMERIC = ["log_area", "bedrooms", "bathrooms", "age_years", "age_missing", "month_index"]
CATEGORICAL = ["locality", "property_type", "furnishing"]
LABEL = "final_amount"


def mae(actual, predicted):
    return float(np.mean(np.abs(np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float))))


def rmse(actual, predicted):
    return float(np.sqrt(np.mean((np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float)) ** 2)))


def mape(actual, predicted):
    actual, predicted = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    if np.any(actual == 0):
        return None
    return float(np.mean(np.abs((actual - predicted) / actual)) * 100)


def beats(model_mae, baseline_mae):
    return model_mae < baseline_mae


def _rows(transaction_type):
    app = create_app()
    with app.app_context():
        rows = Transaction.query.filter_by(transaction_type=transaction_type).order_by(Transaction.deal_date, Transaction.id).all()
        return [dict(id=r.id, deal_date=r.deal_date.isoformat(), area_sqft=r.area_sqft,
                     bedrooms=r.bedrooms, bathrooms=r.bathrooms, age_years=r.age_years,
                     locality=r.locality, property_type=r.property_type, furnishing=r.furnishing,
                     final_amount=r.final_amount) for r in rows]


def _frame(rows):
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["deal_date"] = pd.to_datetime(frame.deal_date)
    frame["month_index"] = (frame.deal_date.dt.year - 2024) * 12 + frame.deal_date.dt.month - 1
    frame["log_area"] = np.log(frame.area_sqft.astype(float))
    frame["age_missing"] = frame.age_years.isna().astype(int)
    return frame


def _matrix():
    numeric = Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())])
    categorical = OneHotEncoder(handle_unknown="ignore", drop="first", sparse_output=False)
    return ColumnTransformer([("numeric", numeric, NUMERIC), ("categorical", categorical, CATEGORICAL)], remainder="drop")


def _evaluate_rows(rows):
    frame = _frame(rows)
    n = len(frame)
    n_train = int(np.floor(.8 * n))
    train, test = frame.iloc[:n_train].copy(), frame.iloc[n_train:].copy()
    result = {"status": "ok" if n >= 60 else "insufficient_data", "n_train": n_train, "n_test": n-n_train,
              "split_date": test.deal_date.min().date().isoformat() if len(test) else None,
              "mae": {}, "rmse": {}, "mape": {}, "improvement_pct": None, "beats_baseline": False,
              "per_locality": {}, "test_predictions": [], "baseline_predictions": [],
              "train_ids": train.id.astype(int).tolist(), "test_ids": test.id.astype(int).tolist()}
    if n < 60:
        return result
    x_train, x_test = train[NUMERIC + CATEGORICAL], test[NUMERIC + CATEGORICAL]
    y_train, y_test = np.log(train[LABEL].astype(float).to_numpy()), test[LABEL].astype(float).to_numpy()
    transformer = _matrix()
    xt = transformer.fit_transform(x_train)
    xv = transformer.transform(x_test)
    ridge = Ridge(alpha=1.0).fit(xt, y_train)
    residual = y_train - ridge.predict(xt)
    smear = float(np.mean(np.exp(residual)))
    ridge_pred = np.exp(ridge.predict(xv)) * smear
    forest = RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=42, n_jobs=1).fit(xt, y_train)
    forest_pred = np.exp(forest.predict(xv))
    ratios = train[LABEL].astype(float) / train.area_sqft.astype(float)
    global_median = float(ratios.median())
    local_medians = train.assign(rs_sqft=ratios).groupby("locality").rs_sqft.median().to_dict()
    fallback_rows = [row.locality not in local_medians or int((train.locality == row.locality).sum()) < 5 for row in test.itertuples()]
    baseline_pred = np.array([(global_median if fallback else local_medians[row.locality]) * row.area_sqft
                              for row, fallback in zip(test.itertuples(), fallback_rows)], dtype=float)
    predictions = {"baseline": baseline_pred, "ridge": ridge_pred, "forest": forest_pred}
    actual = y_test
    for name, predicted in predictions.items():
        result["mae"][name] = mae(actual, predicted)
        result["rmse"][name] = rmse(actual, predicted)
        result["mape"][name] = mape(actual, predicted)
    result["improvement_pct"] = ((result["mae"]["baseline"] - result["mae"]["ridge"]) / result["mae"]["baseline"] * 100) if result["mae"]["baseline"] else None
    result["beats_baseline"] = beats(result["mae"]["ridge"], result["mae"]["baseline"])
    result["test_predictions"] = [{"id": int(i), "actual": float(a), "ridge": float(r), "forest": float(f), "locality": str(loc)}
                                  for i, a, r, f, loc in zip(test.id, actual, ridge_pred, forest_pred, test.locality)]
    result["baseline_predictions"] = [{"id": int(i), "prediction": float(p), "fallback": bool(f)} for i, p, f in zip(test.id, baseline_pred, fallback_rows)]
    result["per_locality"] = {str(loc): {name: mae(group[LABEL], predictions[name][group.index.to_numpy() - test.index[0]])
                         for name in predictions} for loc, group in test.groupby("locality")}
    return result


def evaluate(transaction_type):
    if transaction_type not in ("sale", "rent"):
        raise ValueError("transaction_type must be 'sale' or 'rent'")
    result = _evaluate_rows(_rows(transaction_type))
    result["transaction_type"] = transaction_type
    path = Path(__file__).resolve().parent.parent / "docs" / "model_results.json"
    previous = {}
    if path.exists():
        try: previous = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError): pass
    previous[transaction_type] = result
    path.write_text(json.dumps(previous, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def predict_one(features):
    kind = features.get("transaction_type", "sale")
    result = evaluate(kind)
    rows = _rows(kind)
    frame = _frame(rows)
    if result["status"] != "ok":
        return {"ridge_estimate": None, "baseline_estimate": None, "fallback": True,
                "mae": result["mae"], "n_train": result["n_train"], "n_test": result["n_test"],
                "label": "Indicative estimate, not a valuation."}
    train = frame.iloc[:result["n_train"]]
    x_train = train[NUMERIC + CATEGORICAL]
    medians = train.age_years.median()
    row = {k: features.get(k) for k in CATEGORICAL}
    row.update({"area_sqft": features["area_sqft"], "bedrooms": features["bedrooms"], "bathrooms": features["bathrooms"],
                "age_years": features.get("age_years", medians), "deal_date": features.get("deal_date", train.deal_date.max().date().isoformat()),
                "id": -1, "final_amount": 1})
    one = _frame([row]); transformer = _matrix(); xt = transformer.fit_transform(x_train)
    ridge = Ridge(alpha=1.0).fit(xt, np.log(train[LABEL].astype(float)))
    smear = np.mean(np.exp(np.log(train[LABEL].astype(float)) - ridge.predict(xt)))
    estimate = float(np.exp(ridge.predict(transformer.transform(one[NUMERIC + CATEGORICAL]))[0]) * smear)
    ratios = train[LABEL] / train.area_sqft
    counts = train.groupby("locality").size().to_dict()
    locality = features["locality"]
    fallback = locality not in counts or counts[locality] < 5
    baseline_rate = float(ratios.median()) if fallback else float(ratios[train.locality == locality].median())
    return {"ridge_estimate": estimate, "baseline_estimate": baseline_rate * features["area_sqft"],
            "fallback": fallback, "mae": result["mae"], "n_train": result["n_train"], "n_test": result["n_test"],
            "label": "Indicative estimate, not a valuation."}


def ols_summary(transaction_type):
    import statsmodels.api as sm
    rows = _frame(_rows(transaction_type))
    if len(rows) < 2:
        return {"label": "for interpretation only", "coefficients": []}
    train = rows.iloc[:int(np.floor(.8 * len(rows)))]
    transformer = _matrix(); x = transformer.fit_transform(train[NUMERIC + CATEGORICAL])
    fit = sm.OLS(np.log(train[LABEL].astype(float)), sm.add_constant(x)).fit()
    return {"label": "for interpretation only", "coefficients": [
        {"name": name, "coefficient": float(coef), "p_value": float(p)}
        for name, coef, p in zip(["intercept"] + list(transformer.get_feature_names_out()), fit.params, fit.pvalues)]}


def main():
    print(f"{'Type':<8} {'Model':<12} {'MAE (Rs)':>14} {'RMSE (Rs)':>14} {'MAPE (%)':>12}")
    for kind in ("sale", "rent"):
        result = evaluate(kind)
        for model in ("baseline", "ridge", "forest"):
            if result["status"] == "ok":
                print(f"{kind:<8} {model:<12} {result['mae'][model]:>14,.2f} {result['rmse'][model]:>14,.2f} {result['mape'][model]:>12.2f}")
            else:
                print(f"{kind:<8} {model:<12} insufficient data")


if __name__ == "__main__":
    main()
