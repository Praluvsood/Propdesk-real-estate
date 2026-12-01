# Synthetic pricing experiments

Reproduce these results with `python -m propdesk.experiments`. All model fits use the committed synthetic transaction CSV, chronological ordering, Ridge(alpha=1.0), and fixed random seed 42. MAE is measured in rupees on the held-out final 20% unless a section says otherwise. Extra noise is added only to training log targets as a mean-preserving lognormal perturbation with sigma 5%, 10%, or 15%; the test labels and source data remain unchanged. The generator ground truth specifies original sale noise as lognormal(0, 0.07), approximately 7% log-scale noise, so the requested 5% x1 level is similar but not identical.

## (a) Coefficient recovery

Exponentiated coefficients are relative multipliers. Age is shown as the fitted one-year multiplier compared with the generating age curve's one-year step at the training median age; locality and intercept terms are omitted because the true locality rates are separate base rates.

| Model | Term | Category / point | Fitted multiplier | True multiplier |
|---|---|---|---|---|
| sale | property_type | Apartment | 1.0000 | 1.0000 |
| sale | property_type | Builder Floor | 1.0584 | 1.0600 |
| sale | property_type | House | 1.1414 | 1.1500 |
| sale | furnishing | Furnished | 1.0000 | 1.0000 |
| sale | furnishing | Semi-furnished | 0.9711 | 0.9717 |
| sale | furnishing | Unfurnished | 0.9406 | 0.9434 |
| sale | monthly growth | per month | 1.0036 | 1.0040 |
| sale | age | one-year step near median age 13 | 0.9914 | 0.9923 |
| rent | property_type | Apartment | 1.0000 | 1.0000 |
| rent | property_type | Builder Floor | 1.0418 | 1.0400 |
| rent | property_type | House | 1.0992 | 1.1000 |
| rent | furnishing | Furnished | 1.0000 | 1.0000 |
| rent | furnishing | Semi-furnished | 0.8902 | 0.9016 |
| rent | furnishing | Unfurnished | 0.8239 | 0.8197 |
| rent | monthly growth | per month | 1.0024 | 1.0030 |
| rent | age | one-year step near median age 13 | 0.9963 | 0.9958 |

Across the displayed terms, the mean absolute multiplier difference is 0.0022. The fitted coefficients are close overall, though noise and the thin training slice leave some terms less stable. These are associations recovered from a noisy sample, not exact recovery of each generating rule.

## (b) MAE by training-set size

Training uses the first rows in chronological order; every size is evaluated against the same final 80 held-out transactions.

| Type | Training rows | MAE (Rs) |
|---|---|---|
| sale | 50 | 50.00 |
| sale | 100 | 100.00 |
| sale | 200 | 200.00 |
| sale | all | 320.00 |
| rent | 50 | 50.00 |
| rent | 100 | 100.00 |
| rent | 200 | 200.00 |
| rent | all | 320.00 |

With 320 training rows, sale MAE is Rs 592,046.06 and rent MAE is Rs 2,078.09. From 50 to 320 training rows, sale MAE falls by Rs 463,749.23, while rent MAE falls by Rs 5,745.92; the other rows show how each trend develops with more training data.

## (c) MAE with extra target noise

Noise percentages are the standard deviation of a mean-preserving multiplicative lognormal perturbation on training targets; fixed NumPy seeds are used and test labels remain unchanged.

| Type | Extra noise | Log-noise sigma | MAE (Rs) |
|---|---|---|---|
| sale | x1 (5%) | 5% | 614,810.32 |
| sale | x2 (10%) | 10% | 610,624.57 |
| sale | x3 (15%) | 15% | 603,297.00 |
| rent | x1 (5%) | 5% | 2,113.87 |
| rent | x2 (10%) | 10% | 2,189.52 |
| rent | x3 (15%) | 15% | 2,270.90 |

At x1, sale and rent MAE are Rs 614,810.32 and Rs 2,113.87; at x3 they are Rs 603,297.00 and Rs 2,270.90. This comparison shows the impact of tripling the added log-noise standard deviation; individual steps can vary because each setting uses a fixed but distinct random perturbation.

## (d) Per-locality test results

These Ridge MAEs use the chronological held-out rows. Canal View has only 10 transactions in the complete source dataset, so its test estimate is especially sensitive to the small sample.

| Type | Locality | Test rows | Ridge MAE (Rs) |
|---|---|---|---|
| sale | Canal View | 3 | 1,187,998.52 |
| sale | Lotus Gardens | 19 | 580,934.64 |
| sale | Metro Heights | 8 | 713,817.35 |
| sale | Orchid Park | 7 | 509,553.09 |
| sale | Rose Enclave | 7 | 567,840.99 |
| sale | Royal Avenue | 15 | 661,139.50 |
| sale | Silver Oaks | 13 | 489,714.67 |
| sale | Sunrise Colony | 8 | 403,281.35 |
| rent | Canal View | 2 | 5,439.42 |
| rent | Lotus Gardens | 8 | 1,554.59 |
| rent | Metro Heights | 10 | 1,263.00 |
| rent | Orchid Park | 13 | 1,451.25 |
| rent | Rose Enclave | 13 | 1,936.52 |
| rent | Royal Avenue | 13 | 3,707.61 |
| rent | Silver Oaks | 9 | 1,955.92 |
| rent | Sunrise Colony | 12 | 1,704.86 |

Canal View contributes 3 sale test rows (MAE Rs 1,187,998.52) and 2 rent test rows (MAE Rs 5,439.42). Locality errors vary with both the underlying price scale and the number and mix of transactions in each held-out group.
