# PropDesk — Specification v1.0 (single source of truth)

If code and this file disagree, this file wins. If something is unclear, ask; do not guess.

## 0. Ground rules
- Synthetic data only. No names, phone numbers or addresses exist anywhere. Tenants are `TEN-001`, properties `PROP-001`, leads `LEAD-001`, requirements `REQ-001`.
- No login system (public demo). "Delete" on a property means status = Withdrawn (soft delete). Nothing is hard-deleted from the UI.
- Money: integer rupees. Areas: integer sq ft. Dates: `Date`. Event times: naive `DateTime`.
- `get_as_of()` returns the date from env `AS_OF_DATE` (default 2026-12-01). All business logic uses it instead of today's date.
- Database: SQLite file `instance/propdesk.db` by default; any SQLAlchemy URL in `DATABASE_URL` overrides it. No migrations: the demo DB is rebuilt by `python -m propdesk.seed --reset`. If `AUTO_SEED=1` and the DB is empty at startup, seed it automatically.

## 1. Layout
```
wsgi.py                      # app = create_app()
propdesk/__init__.py         # create_app() application factory, /health
propdesk/config.py  extensions.py  models.py  seed.py  kpi.py
propdesk/matching.py  pipeline.py  rentals.py  pricing.py  leadscore.py  ai.py
propdesk/routes/{listings,requirements,enquiries,rentals,dashboard,pricing,ai}.py
propdesk/templates/  propdesk/static/
tests/   data/synthetic/   docs/
```
`/health` returns `{"status":"ok","application":"PropDesk"}`. CSRF protection (Flask-WTF `CSRFProtect`) on all POST forms. Bootstrap via CDN. Plotly charts via `include_plotlyjs="cdn"`.

## 2. Tables
**properties**: id PK; code UNIQUE; transaction_type; property_type; bedrooms INT>=1; bathrooms INT>=1; area_sqft INT>0; locality; furnishing; age_years INT NULL>=0; asking_price INT NULL (sale only); asking_rent INT NULL (rent only); market_value_estimate INT NULL>0; status; listed_on DATE; available_from DATE; description TEXT NULL; description_status ('none','draft','approved') default 'none'; description_approved_at DATETIME NULL. CHECK: a sale row has asking_price and no asking_rent; a rent row the reverse.
**property_photos**: id; property_id FK; url; sort_order.
**requirements**: id; code UNIQUE; transaction_type; property_type NULL; locality NULL; bedrooms_min/max NULL; area_min/max NULL; budget_min/max NULL; needed_by DATE NULL; created_on DATE; status (`Active`, `Withdrawn`, default `Active`). Withdrawn requirements remain stored and visible, but are excluded from property matching.
**enquiries**: id; code UNIQUE; property_id FK NULL; requirement_id FK NULL; source; budget INT NULL; stage; outcome; created_at DATETIME; closed_at DATETIME NULL; first_response_hours FLOAT NULL.
**stage_events**: id; enquiry_id FK; from_stage NULL; to_stage; changed_at DATETIME.
**tenants**: id; ref UNIQUE.
**leases**: id; code UNIQUE; property_id FK; tenant_id FK; monthly_rent INT; deposit INT; start_date; end_date; due_day INT 1..28; status.
**rent_charges**: id; lease_id FK; due_date DATE; amount_due INT; UNIQUE(lease_id, due_date).
**payments**: id; charge_id FK; amount INT>0; paid_on DATE. (A charge can have several payments = partial payments.)
**transactions** (completed historical deals; NOT current listings): id; code UNIQUE; transaction_type; property_type; locality; bedrooms; bathrooms; area_sqft; furnishing; age_years NULL; final_amount INT (sale price or monthly rent); listed_on DATE; deal_date DATE.
Indexes: properties(locality,status,transaction_type); enquiries(stage,outcome); rent_charges(due_date); transactions(transaction_type,deal_date).

## 3. Allowed values
- transaction_type: `sale`, `rent`. property_type: `Apartment`, `Builder Floor`, `House`. furnishing: `Unfurnished`, `Semi-furnished`, `Furnished`.
- property status: `Available`, `Under Offer`, `Let`, `Sold`, `Withdrawn`. Sale rows use Available/Under Offer/Sold/Withdrawn; rent rows use Available/Under Offer/Let/Withdrawn.
- stage (ordered): `Enquiry`, `Visit`, `Offer`, `Agreement`, `Closed`. outcome: `Open`, `Won`, `Lost`.
- source: `Walk-in`, `Referral`, `Website`, `Social Media`, `Newspaper`. lease status: `Active`, `Expired`.

## 4. Business rules
### 4.1 Matching (`matching.py`)
A requirement matches a property iff it is Active and ALL hold: same transaction_type; property status = Available; property_type equal (if requirement has one); locality equal (if set); bedrooms within [min,max] (null = unbounded); area within [min,max]; price (asking_price for sale, asking_rent for rent) within [budget_min, budget_max] (null min = 0, null max = unbounded); available_from <= needed_by (if set). Return each match with a list of human-readable reasons. Pure database fields; no AI. Withdrawing a requirement sets status to Withdrawn and keeps the record.
### 4.2 Pipeline (`pipeline.py`)
- Creating an enquiry sets stage=Enquiry, outcome=Open, created_at, and writes event (None -> Enquiry).
- Advance exactly one step in order Enquiry->Visit->Offer->Agreement->Closed. No skipping, no going back, no advancing a Won/Lost enquiry. Every advance writes a stage_events row. Old events are never edited or deleted.
- Reaching Closed sets outcome=Won and closed_at=that timestamp; if the linked property is a sale, set it to Sold.
- Mark Lost: allowed only while outcome=Open; stage stays where it reached; sets outcome=Lost and closed_at.
- Invalid actions raise a clear error shown as a flash message (never a crash/500).
### 4.3 Rentals (`rentals.py`)
- Creating a lease requires a rent property with status Available; sets it to Let; creates one rent_charge per month from start to end with due date = due_day of that month.
- `paid(charge)` = sum(payments). `outstanding(charge)` = max(0, amount_due - paid). Overpayment never makes outstanding negative.
- A charge is overdue iff due_date < as_of AND outstanding > 0. `days_overdue = (as_of - due_date).days`. Future charges are never overdue.
- Ageing buckets (overdue only): 1-30, 31-60, 61-90, 90+. Boundaries: 30 -> 1-30; 31 -> 31-60; 60 -> 31-60; 61 -> 61-90; 90 -> 61-90; 91 -> 90+.
- Vacancy: eligible = rent properties with status in (Available, Under Offer, Let). vacant = Available or Under Offer. vacancy_rate = vacant/eligible*100; occupancy = Let/eligible*100; None if eligible = 0. Withdrawn excluded.
- Every property with status Let has exactly one Active lease.

## 5. KPI definitions (`kpi.py`; each returns None, not 0, when the denominator is 0 or data is invalid)
- sale price/sqft = final_amount/area_sqft over sale transactions; rent/sqft likewise over rent transactions. Report the MEDIAN by locality.
- gross yield % = asking_rent*12 / market_value_estimate * 100 per rent property; skip rows where market value is null or <= 0; locality yield = median of those.
- lead conversion % = Won / all enquiries * 100 (cohort filter on created_at).
- days to close = (closed_at - created_at) in days as a float (total_seconds/86400), Won enquiries only; report mean and median.
- days on market = (deal_date - listed_on).days over transactions; mean and median, overall and by locality.
- funnel: reached[stage] = number of enquiries with a stage_events row for that stage; step conversion = reached[next]/reached[this].
- collection rate % for a month = payments received against charges due that month / sum(amount_due) * 100 (only months whose due dates are <= as_of).
- overdue total = sum(outstanding) over overdue charges; ageing = overdue total per bucket.
- Every KPI function accepts optional filters (locality, property_type, transaction_type, date range).

## 6. Synthetic data generator (`seed.py`) — fixed seed 42, idempotent, `--reset` rebuilds everything
Also writes CSV exports to `data/synthetic/` and `data/synthetic/ground_truth.json` (the true generating parameters below).
### 6.1 Localities (fictional) and base rates
| locality | sale Rs/sqft | rent Rs/sqft/month |
|---|---|---|
| Rose Enclave | 8200 | 24 |
| Lotus Gardens | 7600 | 22 |
| Royal Avenue | 9400 | 27 |
| Metro Heights | 6800 | 19 |
| Sunrise Colony | 5600 | 16 |
| Orchid Park | 6200 | 17 |
| Silver Oaks | 5000 | 14 |
| Canal View | 4600 | 13 |
### 6.2 True value rules
- bedrooms: 1 (15%), 2 (40%), 3 (35%), 4 (10%). area = round(350 + 330*bedrooms + Normal(0,70)), clipped to [350, 3000]. bathrooms = max(1, bedrooms - choice{0,1}). age_years uniform 0..25.
- month_index = whole months since 2024-01 (0..34).
- sale_value = base_sale * area * type_mult * furn_mult * age_mult * (1.004^month_index) * noise. type_mult: Apartment 1.00, Builder Floor 1.06, House 1.15. furn_mult: Unfurnished 1.00, Semi 1.03, Furnished 1.06. age_mult = max(0.75, 1 - 0.007*age). noise = lognormal(0, 0.07).
- rent_value = base_rent * area * type_mult * furn_mult * age_mult * (1.003^month_index) * noise. type_mult: 1.00, 1.04, 1.10. furn_mult: 1.00, 1.10, 1.22. age_mult = max(0.85, 1 - 0.004*age). noise = lognormal(0, 0.09).
- 2% of transactions are outliers (x1.35 or x0.70). 3% of transaction age_years are missing (NULL). Round sale to nearest 1000, rent to nearest 500.
### 6.3 Counts and structure
- transactions: 400 sale + 400 rent, deal dates 2024-01-01..2026-11-30. Canal View is deliberately thin: exactly 10 sale and 10 rent deals. listed_on = deal_date - days_on_market, days_on_market = clip(round(gamma(shape 3, scale 14)), 7, 150) (x1.5 for Canal View).
- properties: 60 sale + 60 rent. Sale status: 40 Available, 8 Under Offer, 8 Sold, 4 Withdrawn. Rent status: 36 Let, 14 Available, 4 Under Offer, 6 Withdrawn (so vacancy = 18/54 = 33.33%). asking_price = noise-free sale value * Uniform(1.00,1.10) rounded to 1000. market_value_estimate = noise-free sale value (also for rent properties, using the sale formula). Demo guarantees: at least 4 Available rent properties have available_from in December 2026, and at least 2 of those are 2-bedroom with asking_rent <= 25000.
- photos: 1-3 per property, url = `/placeholder/<code>/<n>.svg` (a locally generated SVG card; no external images).
- requirements: 100 (60 buyer/40 tenant). At least 30 have >=1 matching property and at least 5 have none.
- tenants: 44. leases: 36 Active (one per Let property; start between 2025-06-01 and 2026-10-01; end = start + 12 months - 1 day; at least 3 end within 60 days after as_of; due_day from {1,5,7,10}) + 8 Expired (on Available rent properties, ended before as_of, all charges fully paid).
- payment behaviour of Active leases: ~26 reliable (full payment 0-5 days after due), ~4 late (full payment 8-25 days after due; none recorded if that date is after as_of), 2 chronic partial payers (pay 40-80% of some charges), 4 delinquent (stopped paying: unpaid charges begin at least 95 days before as_of, so some are in 90+ and later ones fall in 61-90, 31-60 and 1-30). Guarantee: every ageing bucket contains at least 2 charges and at least 5 charges are partially paid.
- enquiries: 600 created 2025-01-01..2026-11-30 (about 70% linked to a property, rest to a requirement). budget = linked asking amount * Uniform(0.6,1.3). first_response_hours = exponential(mean 8). Hidden conversion rule: logit = -2.4 + 3.0*(clip(budget/ask,0.6,1.3) - 0.9) + 0.5*[source=Referral] + 0.3*[source=Walk-in] - 0.04*min(response_hours,48) + Normal(0,0.7); p = sigmoid(logit). Created in the last 30 days before as_of -> Open at a random stage. Otherwise Won with probability p (all five stage events, gaps exponential mean 6 days), else Lost at a random stage (weights Enquiry 40%, Visit 30%, Offer 20%, Agreement 10%).
- No field may contain a phone-number pattern or a person name.

## 7. Pricing model (`pricing.py`)
- Use transactions only; sale and rent are separate models. Never use asking prices as labels.
- Sort by (deal_date, id). Train = first floor(0.8*n); test = the rest. All train dates <= all test dates. Fit everything (imputer, scaler, encoder, medians) on train only.
- Features: log(area_sqft), bedrooms, bathrooms, age_years (median-imputed + missing flag), month_index, locality, property_type, furnishing (one-hot, unknown ignored). Target: log(final_amount).
- Main model: Ridge(alpha=1.0) with StandardScaler on numeric columns. Convert predictions back with exp() times a smearing factor = mean(exp(train residuals)). Comparison model: RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=42).
- Baseline (the OFFICIAL comparison): median Rs/sqft by locality (train only) x property area. If a locality has fewer than 5 train rows or is unseen, use the GLOBAL train median Rs/sqft and mark the row `fallback=True`.
- Metrics on the same test rows for baseline, Ridge and forest: MAE, RMSE, MAPE. improvement_pct = (baseline_MAE - ridge_MAE)/baseline_MAE*100. beats_baseline = ridge_MAE < baseline_MAE (strict). Also report per-locality MAE for test rows.
- If n < 60: status = "insufficient_data" and no metrics are shown.
- `evaluate(transaction_type)` returns a dict with keys: status, n_train, n_test, split_date, mae, rmse, mape (each a dict model->value), improvement_pct, beats_baseline, per_locality, test_predictions, baseline_predictions, train_ids, test_ids. Save the latest results to `docs/model_results.json`.
- `predict_one(property_features)` returns ridge estimate, baseline estimate, fallback flag, relevant MAEs, sample counts, and the label "Indicative estimate, not a valuation."
- statsmodels OLS on the same training matrix (drop_first dummies) shows coefficients and p-values on the pricing page, labelled "for interpretation only".
- `propdesk/experiments.py` (runnable script) writes `docs/experiments.md`: (a) coefficient recovery vs ground_truth.json, (b) MAE vs training size (50,100,200,all), (c) MAE vs extra noise (x1,x2,x3), (d) per-locality results incl. Canal View.

## 8. Lead scoring (`leadscore.py`)
- Scored AT ENQUIRY TIME. Allowed features ONLY: source, budget_ratio (budget/asking, clipped 0.6..1.3, median-imputed), first_response_hours (capped 48), transaction_type, property_type (of linked property, else "Unknown"). FORBIDDEN as features: stage, outcome, closed_at, visits, stage_events, anything dated after creation.
- Only Won/Lost enquiries are labelled (Won=1). Chronological split 80/20 by created_at. LogisticRegression(max_iter=1000). Report accuracy, ROC-AUC and the base-rate accuracy on the test set.
- If fewer than 30 Won or fewer than 30 Lost labelled rows: use a transparent rule-based score and label it "rule-based fallback", never "machine learning".
- Output per enquiry: probability 0-100 and top 3 contributing factors (labelled "associations, not causes"). The data is synthetic, so the page says the model only recovers the simulated rules.

## 9. AI features (`ai.py`)
- Descriptions: input = non-personal property fields only. Provider order: Gemini if GEMINI_API_KEY and GEMINI_MODEL are set (package google-genai; check current docs for the call syntax), else a deterministic template labelled "Template draft (no AI model used)". Never invent amenities, distances or facilities not provided. Saved as description_status='draft'; a person must click Approve (sets 'approved' and the timestamp). Only drafts can be approved.
- Natural-language search: first try the deterministic parser; if a Gemini key is set, may use Gemini to extract JSON. Either way the output is a dict that is validated against ALLOWED = {transaction_type, property_type, bedrooms, locality, max_amount, min_amount, vacant_this_month}; unknown keys dropped; values type-checked; locality must be a known locality; bedrooms 1-10; amounts positive. The dict then drives normal SQLAlchemy filters. No raw SQL from user or model.
- Parser must handle: "2BHK"/"2 bhk"/"3 bedroom"; "rent"/"to let" -> rent, "sale"/"buy" -> sale; "under/below/up to/max 25000", "25k", "1.2 lakh/lac", "1 crore"; known locality names (case-insensitive); "flat/apartment", "house", "builder floor"; "vacant this month/available this month" -> status Available and available_from <= end of the as_of month.
- Expected examples: "2BHK flats under 25000 rent vacant this month" -> {transaction_type: rent, property_type: Apartment, bedrooms: 2, max_amount: 25000, vacant_this_month: true}. "3 bhk house for sale in Rose Enclave under 1.5 crore" -> {sale, House, 3, Rose Enclave, 15000000}.
- The page always shows which filters were understood, so the user can see and correct them.

## 10. Pages (navigation on every page)
Dashboard | Properties (list, filter, add, edit, withdraw, photos, status) | Requirements (list, add, edit, matches with reasons) | Enquiries (list, add, detail with stage buttons, history, mark lost) | Rent (leases, charges, record payment, ageing, vacancy) | Pricing (evaluation tables, charts, predict form, OLS table) | AI Assistant (description drafts + approval, natural-language search) | About (data is synthetic, methodology, limitations). Empty states and flash messages everywhere. Forms validate input and never crash on bad input.

## 11. Required tests (write them; never weaken them)
- **seed**: counts match section 6; running twice gives identical row counts and an identical checksum of key columns; all foreign keys valid; all amounts > 0; every Let property has exactly one Active lease; vacancy = 18/54; no phone-like or name-like strings; ground_truth.json exists.
- **matching**: one requirement that matches exactly 2 hand-built properties; one that matches none; boundary values included; non-Available properties excluded.
- **pipeline**: full path writes 5 events; skipping a stage is rejected; going back is rejected; Lost freezes the enquiry; closing sets Won and closed_at; days_to_close for created 2026-01-01 00:00 and closed 2026-01-11 12:00 equals 10.5; conversion 1 won of 4 = 25.0; zero enquiries -> None.
- **rentals**: partial payment leaves the right outstanding; overpayment gives outstanding 0; future charge is not overdue; ageing boundary days 1, 30, 31, 60, 61, 90, 91 land in the right buckets; collection rate with zero due -> None; vacancy hand example 1 Let + 1 Available + 1 Withdrawn = 50.0.
- **kpi**: every KPI function equals an independent pandas/pure-Python recomputation on the seeded DB; yield skips null/zero market value; medians by locality verified on a tiny hand-built set.
- **pricing** (T1-T10): T1 train/test ids disjoint and every train date <= every test date. T2 changing test-row amounts to extreme values does not change any baseline median. T3 mae([5,2,5] errors) = 4 exactly. T4 a function `beats(model_mae, base_mae)` is False when model_mae >= base_mae, including equal. T5 an unseen locality gets global train median Rs/sqft x area with fallback=True. T6 all predictions are finite and positive. T7 same data and seed -> identical metrics. T8 n < 60 -> status insufficient_data. T9 mape hand example. T10 predict_one returns both estimates plus the "Indicative estimate" label.
- **leadscore**: the feature list contains none of the forbidden names; fallback triggers when labels are too few; probabilities are in [0,1].
- **ai**: parser examples in section 9; invalid or hostile input ("'; DROP TABLE properties;--") is rejected or ignored and the DB is untouched; description starts as draft, only a draft can be approved; works with no API key.
- **app**: every page returns 200 on seeded data; POST without CSRF token is rejected; /health works; bad form input returns a validation message, not a 500.

## 12. Definition of done
All tests pass; app starts from an empty DB with `AUTO_SEED=1`; every nav page works; README documents setup, data policy, metrics (from `docs/model_results.json`) and limitations; no secrets in git.
