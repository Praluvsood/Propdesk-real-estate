# Pricing methodology

## Page 1 — objective and method

### Business objective

The pricing tool gives an indicative estimate from completed synthetic transactions. It compares a feature-based model with a simple locality benchmark so users can see whether property attributes add useful predictive information. It is a learning and decision-support aid, not a formal valuation or a promise of a sale or rent amount.

### Separate sale and rent models

Sale prices and monthly rents are different outcomes with different scales and generating patterns. The project therefore fits and evaluates one model for sale and another for rent; it does not mix sale amounts with monthly rents or use current asking prices as labels. Both models use completed transactions only.

### Synthetic data and its true generating rules

The fixed-seed generator creates 400 sale and 400 rent transactions across eight fictional localities, dated from 2024-01-01 through 2026-11-30. Locality-specific base rates range from Rs 4,600 to Rs 9,400 per sq ft for sale and Rs 13 to Rs 27 per sq ft per month for rent. Bedroom counts are drawn with probabilities 15%, 40%, 35%, and 10% for one through four bedrooms. Area is `round(350 + 330 × bedrooms + Normal(0, 70))`, clipped to 350–3,000 sq ft; bathrooms are at least one and usually bedrooms or bedrooms minus one. Age is drawn uniformly from 0 to 25 years.

The true sale amount is locality base rate × area × property-type multiplier × furnishing multiplier × age multiplier × `1.004^month_index` × lognormal noise. Type multipliers are 1.00 (Apartment), 1.06 (Builder Floor), and 1.15 (House); furnishing multipliers are 1.00, 1.03, and 1.06 from Unfurnished through Furnished; age multiplier is `max(0.75, 1 − 0.007 × age)`. Rent uses the rent base rate, type multipliers 1.00/1.04/1.10, furnishing multipliers 1.00/1.10/1.22, age multiplier `max(0.85, 1 − 0.004 × age)`, and monthly growth `1.003^month_index`. Sale noise is lognormal(0, 0.07); rent noise is lognormal(0, 0.09). Two percent of transactions receive an additional ×1.35 or ×0.70 outlier multiplier, three percent have missing age, and values are rounded to the nearest Rs 1,000 for sale or Rs 500 for rent. Canal View is deliberately sparse, with 10 transactions of each type.

### Inputs, target, split, and models

Features are log(area_sqft), bedrooms, bathrooms, age_years (median-imputed with a separate missing-age flag), month_index, locality, property_type, and furnishing. The categorical fields are one-hot encoded, with unknown categories ignored. The target is `log(final_amount)`; predictions are converted back to rupees with the exponential function and a smearing correction based on the mean exponentiated training residual.

For each transaction type, rows are sorted by (deal_date, id). The first floor(80% of rows) form training data and the remainder form the chronological test set; preprocessing and learned values are fit on training rows only. The main model is Ridge regression with alpha = 1.0 and standardized numeric columns.

The official baseline computes the training-set median rupees per sq ft for each locality, then multiplies it by the property's area. If the locality has fewer than five training rows or is unseen, it uses the global training median rupees per sq ft; that prediction is marked as a fallback.

### Evaluation measures

All measures compare predictions with actual test-set amounts on the same held-out rows. For actual values `yᵢ`, predictions `ŷᵢ`, and `n` test observations:

- **MAE** = `(1/n) × Σ |yᵢ − ŷᵢ|` — average absolute error, in rupees.
- **RMSE** = `√[(1/n) × Σ (yᵢ − ŷᵢ)²]` — gives larger errors more weight, in rupees.
- **MAPE** = `(100/n) × Σ |(yᵢ − ŷᵢ) / yᵢ|` — average absolute percentage error.

Improvement is `(baseline MAE − Ridge MAE) / baseline MAE × 100`. Ridge beats the baseline only when its MAE is strictly lower.

## Page 2 — results and interpretation

### Held-out results

Amounts below are from the saved evaluation results; metrics are rounded to two decimal places for readability.

| Type | Train | Test | Split date | Model | MAE (Rs) | RMSE (Rs) | MAPE (%) | Ridge improvement vs baseline | Ridge beats baseline? |
|---|---:|---:|---|---|---:|---:|---:|---:|---|
| Sale | 320 | 80 | 2026-05-04 | Locality median baseline | 932,432.99 | 1,193,569.82 | 9.60 | — | — |
| Sale | 320 | 80 | 2026-05-04 | Ridge | 592,046.06 | 757,965.38 | 6.50 | 36.51% | Yes |
| Sale | 320 | 80 | 2026-05-04 | Random forest | 973,178.67 | 1,328,250.07 | 10.24 | — | — |
| Rent | 320 | 80 | 2026-04-24 | Locality median baseline | 2,655.83 | 3,576.94 | 10.20 | — | — |
| Rent | 320 | 80 | 2026-04-24 | Ridge | 2,078.09 | 2,886.99 | 8.32 | 21.75% | Yes |
| Rent | 320 | 80 | 2026-04-24 | Random forest | 3,348.74 | 4,486.50 | 13.83 | — | — |

The test rows begin on the split date shown. Ridge beat the official baseline for both sale and rent. It also had lower MAE, RMSE, and MAPE than the evaluated forest for both outcomes in these saved results.

### Experiments

**Coefficient recovery.** The experiment compares exponentiated fitted coefficients with known generating multipliers; locality and intercept terms are omitted, and age is compared near the training median. The reported mean absolute multiplier difference is 0.0022, suggesting close recovery for displayed terms while remaining an association estimate from a noisy sample.

**Training-set size.** The report says each chronological training-size run is assessed against the same final 80 held-out transactions. Its table lists MAE values of 50.00, 100.00, 200.00, and 320.00 for training sizes 50, 100, 200, and all, for both sale and rent; the accompanying text instead reports the 320-row MAEs as Rs 592,046.06 (sale) and Rs 2,078.09 (rent), and says error falls from 50 to 320 rows. These figures conflict within the experiment report, so the size table should not be interpreted as valid measured MAEs without correcting and rerunning that experiment.

**Added target noise.** Mean-preserving lognormal noise is added to training log targets at 5%, 10%, or 15%; test labels remain unchanged. Reported sale MAEs are Rs 614,810.32, Rs 610,624.57, and Rs 603,297.00, while rent MAEs are Rs 2,113.87, Rs 2,189.52, and Rs 2,270.90; the report notes that individual steps can vary with the fixed perturbations.

**Locality results.** Ridge's held-out MAE varies by locality: Canal View is Rs 1,187,998.52 across three sale test rows and Rs 5,439.42 across two rent test rows. The thin locality sample makes these estimates particularly sensitive to the few transactions in the test period.

### Interpretation and limits

On this generated dataset, the feature-based Ridge model improves on the locality-only benchmark for both transaction types, and the fitted terms broadly track the known rules. This demonstrates performance on data produced by controlled rules; it does not establish accuracy in a live property market. The dataset is synthetic, its features are simplified, and it does not reproduce real market noise or the full range of property differences. Small, thin localities such as Canal View have especially uncertain locality-level results.

With real family records, I would first anonymise them and remove direct identifiers, then validate the model on a later hold-out period that was not used for fitting or model choices. I would also add reliable property details such as floor and amenities, while keeping sale and rent models separate and checking that each field is consistently recorded.
