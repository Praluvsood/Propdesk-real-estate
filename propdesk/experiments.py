"""Reproducible experiments for the synthetic transaction pricing model.

Run with ``python -m propdesk.experiments``. The script reads the committed
synthetic CSV and ground-truth JSON; it does not need a seeded database.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "synthetic"
DOC = ROOT / "docs" / "experiments.md"
NUMERIC = ["log_area", "bedrooms", "bathrooms", "age_years", "age_missing", "month_index"]
CATEGORICAL = ["locality", "property_type", "furnishing"]
SEED = 42


def _data(kind):
    frame = pd.read_csv(DATA / "transactions.csv")
    frame = frame[frame.transaction_type == kind].copy()
    frame["deal_date"] = pd.to_datetime(frame.deal_date)
    frame["month_index"] = (frame.deal_date.dt.year - 2024) * 12 + frame.deal_date.dt.month - 1
    frame["log_area"] = np.log(frame.area_sqft.astype(float))
    frame["age_missing"] = frame.age_years.isna().astype(int)
    frame["age_years"] = frame.age_years.fillna(frame.age_years.median())
    return frame.sort_values(["deal_date", "code"], kind="stable").reset_index(drop=True)


def _transformer():
    return ColumnTransformer([
        ("numeric", Pipeline([("scale", StandardScaler())]), NUMERIC),
        ("categorical", OneHotEncoder(handle_unknown="ignore", drop="first", sparse_output=False), CATEGORICAL),
    ])


def _fit_predict(train, test, train_target=None):
    transformer = _transformer()
    x_train = transformer.fit_transform(train[NUMERIC + CATEGORICAL])
    x_test = transformer.transform(test[NUMERIC + CATEGORICAL])
    y = np.log(train.final_amount.to_numpy(float)) if train_target is None else train_target
    model = Ridge(alpha=1.0).fit(x_train, y)
    smear = float(np.mean(np.exp(y - model.predict(x_train))))
    return np.exp(model.predict(x_test)) * smear, model, transformer


def _mae(actual, predicted):
    return float(np.mean(np.abs(np.asarray(actual, dtype=float) - np.asarray(predicted, dtype=float))))


def _coefficient_rows():
    truth = json.loads((DATA / "ground_truth.json").read_text(encoding="utf-8"))
    rows = []
    for kind in ("sale", "rent"):
        frame = _data(kind)
        train = frame.iloc[:int(.8 * len(frame))]
        _, model, transformer = _fit_predict(train, train)
        names = transformer.get_feature_names_out()
        params = dict(zip(names, model.coef_))
        generating = truth[f"{kind}_multipliers"]
        # OneHotEncoder sorts categories and drops the first; compare relative effects.
        for group, values, prefix in (("property_type", generating["type"], "categorical__property_type_"),
                                      ("furnishing", generating["furnishing"], "categorical__furnishing_")):
            reference = sorted(values)[0]
            rows.append((kind, group, reference, 1.0, 1.0))
            for category in sorted(values):
                if category == reference:
                    continue
                actual = values[category]
                key = prefix + category
                fitted = float(np.exp(params.get(key, 0.0)))
                rows.append((kind, group, category, fitted, float(actual) / float(values[reference])))
        growth = float(np.exp(params["numeric__month_index"] / train.month_index.std(ddof=0)))
        rows.append((kind, "monthly growth", "per month", growth, float(generating["monthly_growth"])))
        age_rate = .007 if kind == "sale" else .004
        age_floor = .75 if kind == "sale" else .85
        age = float(train.age_years.median())
        true_age_step = max(age_floor, 1 - age_rate * (age + 1)) / max(age_floor, 1 - age_rate * age)
        fitted_age_step = float(np.exp(params["numeric__age_years"] / train.age_years.std(ddof=0)))
        rows.append((kind, "age", f"one-year step near median age {age:.0f}", fitted_age_step, true_age_step))
    return rows


def _training_sizes():
    rows = []
    for kind in ("sale", "rent"):
        frame = _data(kind)
        test = frame.iloc[320:]
        for label, size in (("50", 50), ("100", 100), ("200", 200), ("all", 320)):
            train = frame.iloc[:size]
            pred, _, _ = _fit_predict(train, test)
            rows.append((kind, label, size, _mae(test.final_amount, pred)))
    return rows


def _noise_results():
    rows = []
    for kind in ("sale", "rent"):
        frame = _data(kind)
        train, test = frame.iloc[:320], frame.iloc[320:]
        target = np.log(train.final_amount.to_numpy(float))
        # Multiplicative lognormal perturbation; test labels are never changed.
        for multiplier, sigma in ((1, .05), (2, .10), (3, .15)):
            rng = np.random.default_rng(SEED + multiplier + (0 if kind == "sale" else 100))
            noisy = target + rng.normal(-0.5 * sigma**2, sigma, size=len(target))
            pred, _, _ = _fit_predict(train, test, noisy)
            rows.append((kind, f"x{multiplier} ({sigma:.0%})", sigma, _mae(test.final_amount, pred)))
    return rows


def _locality_results():
    rows = []
    for kind in ("sale", "rent"):
        frame = _data(kind)
        train, test = frame.iloc[:320], frame.iloc[320:]
        pred, _, _ = _fit_predict(train, test)
        test = test.assign(prediction=pred)
        for locality, group in test.groupby("locality", sort=True):
            rows.append((kind, locality, len(group), _mae(group.final_amount, group.prediction)))
    return rows


def _table(headers, rows, formatters=None):
    formatters = formatters or [str] * len(headers)
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    out.extend("| " + " | ".join(fmt(value) for fmt, value in zip(formatters, row)) + " |" for row in rows)
    return "\n".join(out)


def build_report():
    coef = _coefficient_rows()
    sizes = _training_sizes()
    noise = _noise_results()
    localities = _locality_results()
    coef_err = float(np.mean([abs(a - b) for _, _, _, a, b in coef]))
    size_all = {kind: mae for kind, label, _, mae in sizes if label == "all"}
    size_50 = {kind: mae for kind, label, _, mae in sizes if label == "50"}
    noise3 = {kind: mae for kind, label, _, mae in noise if label.startswith("x3 ")}
    noise1 = {kind: mae for kind, label, _, mae in noise if label == "x1 (5%)"}
    canal = {kind: (count, mae) for kind, place, count, mae in localities if place == "Canal View"}
    text = f"""# Synthetic pricing experiments

Reproduce these results with `python -m propdesk.experiments`. All model fits use the committed synthetic transaction CSV, chronological ordering, Ridge(alpha=1.0), and fixed random seed 42. MAE is measured in rupees on the held-out final 20% unless a section says otherwise. Extra noise is added only to training log targets as a mean-preserving lognormal perturbation with sigma 5%, 10%, or 15%; the test labels and source data remain unchanged. The generator ground truth specifies original sale noise as lognormal(0, 0.07), approximately 7% log-scale noise, so the requested 5% x1 level is similar but not identical.

## (a) Coefficient recovery

Exponentiated coefficients are relative multipliers. Age is shown as the fitted one-year multiplier compared with the generating age curve's one-year step at the training median age; locality and intercept terms are omitted because the true locality rates are separate base rates.

{_table(["Model", "Term", "Category / point", "Fitted multiplier", "True multiplier"], coef, [str, str, str, lambda x:f"{x:.4f}", lambda x:f"{x:.4f}"])}

Across the displayed terms, the mean absolute multiplier difference is {coef_err:.4f}. {"The fitted coefficients are close overall, though noise and the thin training slice leave some terms less stable." if coef_err < .10 else "The fitted coefficients show noticeable differences from the generating values, consistent with sampling noise and omitted nonlinear structure."} These are associations recovered from a noisy sample, not exact recovery of each generating rule.

## (b) MAE by training-set size

Training uses the first rows in chronological order; every size is evaluated against the same final 80 held-out transactions.

{_table(["Type", "Training rows", "MAE (Rs)"], sizes, [str, str, lambda x:f"{x:,.2f}"])}

With 320 training rows, sale MAE is Rs {size_all['sale']:,.2f} and rent MAE is Rs {size_all['rent']:,.2f}. From 50 to 320 training rows, sale MAE {"falls" if size_all['sale'] < size_50['sale'] else "rises"} by Rs {abs(size_all['sale']-size_50['sale']):,.2f}, while rent MAE {"falls" if size_all['rent'] < size_50['rent'] else "rises"} by Rs {abs(size_all['rent']-size_50['rent']):,.2f}; the other rows show how each trend develops with more training data.

## (c) MAE with extra target noise

Noise percentages are the standard deviation of a mean-preserving multiplicative lognormal perturbation on training targets; fixed NumPy seeds are used and test labels remain unchanged.

{_table(["Type", "Extra noise", "Log-noise sigma", "MAE (Rs)"], noise, [str, str, lambda x:f"{x:.0%}", lambda x:f"{x:,.2f}"])}

At x1, sale and rent MAE are Rs {noise1['sale']:,.2f} and Rs {noise1['rent']:,.2f}; at x3 they are Rs {noise3['sale']:,.2f} and Rs {noise3['rent']:,.2f}. This comparison shows the impact of tripling the added log-noise standard deviation; individual steps can vary because each setting uses a fixed but distinct random perturbation.

## (d) Per-locality test results

These Ridge MAEs use the chronological held-out rows. Canal View has only 10 transactions in the complete source dataset, so its test estimate is especially sensitive to the small sample.

{_table(["Type", "Locality", "Test rows", "Ridge MAE (Rs)"], localities, [str, str, str, lambda x:f"{x:,.2f}"])}

Canal View contributes {canal['sale'][0]} sale test rows (MAE Rs {canal['sale'][1]:,.2f}) and {canal['rent'][0]} rent test rows (MAE Rs {canal['rent'][1]:,.2f}). Locality errors vary with both the underlying price scale and the number and mix of transactions in each held-out group.
"""
    DOC.write_text(text, encoding="utf-8")
    return DOC


def main():
    path = build_report()
    print(f"Wrote {path.relative_to(ROOT).as_posix()}")
    print(f"Rows: sale={len(_data('sale'))}, rent={len(_data('rent'))}; seed={SEED}")
    results = {(kind, place): count for kind, place, count, _ in _locality_results()}
    print(f"Canal View held-out rows: sale={results.get(('sale', 'Canal View'), 0)}, rent={results.get(('rent', 'Canal View'), 0)}")


if __name__ == "__main__":
    main()
