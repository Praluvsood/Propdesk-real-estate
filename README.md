# PropDesk

PropDesk is a real-estate management and analytics demo built as an MSBA portfolio project. It brings property listings, buyer and tenant requirements, enquiries, rental operations, market KPIs, indicative pricing estimates, lead scoring, and an AI-assisted search and description workflow into one Flask web app. The demo is designed to show how operational data and transparent analytics can support a small brokerage or property manager; it is not a production transaction system or a source of property valuations.

## Business problem

Property teams often track listings, prospective clients, enquiry progress, rent collection, and market performance in separate tools. That makes it harder to find suitable listings, follow a lead through to a result, spot overdue rent, and compare asking prices with historical deals. PropDesk demonstrates how those records and measures can live in one place, with matching reasons and model caveats visible to the user.

## Features

- Browse, filter, add, edit, and withdraw sale and rental listings; attach locally generated placeholder photos.
- Record buyer and tenant requirements and match them to available properties using explicit criteria and human-readable reasons.
- Track enquiries through Enquiry → Visit → Offer → Agreement → Closed, or mark them Lost, with an event history.
- Manage leases, monthly rent charges, partial payments, overdue balances, ageing buckets, vacancy, and occupancy.
- View dashboard KPIs, locality summaries, and charts.
- Evaluate separate sale and rent pricing models, compare estimates, view an indicative estimate for a property, and inspect OLS output for interpretation.
- Score leads using only information available when the enquiry arrived; show contributing factors as associations.
- Search listings with natural language and draft property descriptions. Gemini is optional; without it, search uses a deterministic parser and descriptions use a labelled template.
- Show a synthetic-data banner throughout the app. The About page is currently a placeholder.

## Data policy and synthetic data

All application data is synthetic. There are no real clients, tenants, transactions, names, phone numbers, or street addresses. Seeded records use identifiers such as `PROP-001`, `TEN-001`, and `LEAD-001`, and locality names are fictional. Run `python -m propdesk.seed --reset` to create a deterministic dataset using fixed random seed 42. The generator creates 800 historical transactions (400 sales and 400 rents), listings, requirements, leases, payments, enquiry histories, and CSV exports under `data/synthetic/`; it also writes `ground_truth.json` with the simulation parameters. Prices are generated from fictional locality base rates, property attributes, time trends, and random variation, including a small number of outliers and missing ages. The data exists to make app workflows and model evaluation reproducible, not to represent a real market or train a deployable model.

## Tech stack

- Python 3.12, Flask, Flask-SQLAlchemy, SQLAlchemy, SQLite
- Flask-WTF for CSRF protection
- pandas, NumPy, scikit-learn, and statsmodels for analytics and models
- Plotly for charts; Bootstrap 5 loaded from a CDN
- Optional Gemini integration through `google-genai`
- Gunicorn and Render for the hosted demo

## Architecture

The Flask application factory in `propdesk/__init__.py` configures the app and registers page routes. Routes handle HTTP forms and render Jinja templates; business rules and calculations live in separate modules. SQLAlchemy models persist the operational data. SQLite is the default local database; `DATABASE_URL` can override it. The demo has no login system, and property withdrawal is a soft status change.

| File or folder | Purpose in plain language |
| --- | --- |
| `wsgi.py` | Provides the Flask app object used to start the server. |
| `propdesk/__init__.py` | Creates the app, enables CSRF protection, registers pages, and optionally seeds an empty database. |
| `propdesk/config.py` | Reads settings such as database URL, secret key, and the business date. |
| `propdesk/models.py` | Defines database tables and their relationships. |
| `propdesk/seed.py` | Builds the repeatable synthetic database and CSV/ground-truth exports. |
| `propdesk/routes/` | Handles page requests and form submissions for listings, requirements, enquiries, rent, dashboard, pricing, and AI tools. |
| `propdesk/templates/` | Contains the HTML templates for the pages. |
| `propdesk/static/` | Holds static app assets. |
| `propdesk/matching.py` | Applies deterministic property-to-requirement matching rules. |
| `propdesk/pipeline.py` | Enforces enquiry stage transitions and history. |
| `propdesk/rentals.py` | Creates rent charges and calculates payment balances, overdue status, ageing, and vacancy. |
| `propdesk/kpi.py` | Holds pure KPI calculations used by the dashboard. |
| `propdesk/pricing.py` | Trains, evaluates, and applies sale and rent pricing estimates. |
| `propdesk/leadscore.py` | Builds enquiry-time lead features, scores, and evaluation metrics. |
| `propdesk/ai.py` | Generates description drafts and parses/validates search filters. |
| `docs/SPEC.md` | The detailed product and data specification. |
| `docs/model_results.json` | Saved pricing evaluation results reported below. |
| `tests/` | Automated checks for the app and its business rules. |

## KPI definitions

All business-date calculations use `get_as_of()`, configured by `AS_OF_DATE` and defaulting to `2026-12-01`. KPIs support applicable locality, property type, transaction type, and date filters. A KPI is `None` where its denominator is zero or the data is invalid.

- **Sale price per sq ft / rent per sq ft:** final amount divided by area for completed sale or rent transactions; reported as the median by locality.
- **Gross rental yield:** monthly asking rent × 12 ÷ market value estimate × 100; locality results are medians, excluding missing or non-positive market values.
- **Lead conversion:** Won enquiries ÷ all enquiries in the created-date cohort × 100.
- **Days to close:** elapsed days from enquiry creation to close for Won enquiries; mean and median.
- **Days on market:** deal date minus listing date; mean and median overall and by locality.
- **Enquiry funnel:** number of enquiries with a recorded event at each stage; step conversion is the next-stage count divided by the current-stage count.
- **Rent collection rate:** payments received against charges due in a month ÷ amount due for that month × 100, for charges due on or before the business date.
- **Overdue rent and ageing:** outstanding amounts on charges past their due date, grouped into 1–30, 31–60, 61–90, and 90+ day buckets.
- **Vacancy and occupancy:** Available or Under Offer rent properties ÷ eligible rent properties, and Let properties ÷ eligible rent properties; Withdrawn properties are excluded.

## Pricing method and actual evaluation results

Sale and rent are evaluated separately using completed historical transactions only; asking prices are never the training labels. Rows are sorted by deal date and ID, then split chronologically: the first 80% for training and the final 20% for testing. Imputation, scaling, encoding, and locality medians are fit on training data only. The features include log area, bedrooms, bathrooms, age and a missing-age flag, month index, locality, property type, and furnishing.

The **official baseline** predicts area multiplied by the training-set median rupees per sq ft for that locality. For a locality with fewer than five training rows, or an unseen locality, it uses the global training median. **Ridge** regression (`alpha=1.0`) is the primary model; its log-price predictions are converted back with a training-residual smearing factor. A **Random Forest** is included as a second model (`300` trees, minimum leaf size `3`, random state `42`). Metrics use the same chronological test rows: MAE and RMSE are in rupees; MAPE and improvement are percentages. Improvement compares Ridge MAE to baseline MAE.

Numbers below are copied from the current `docs/model_results.json` evaluation (400 transactions per type; 320 training rows and 80 test rows in each split):

| Type | Split date | Model | MAE (₹) | RMSE (₹) | MAPE (%) |
| --- | --- | --- | ---: | ---: | ---: |
| Sale | 2026-05-04 | Baseline | 932,432.99 | 1,193,569.82 | 9.6046 |
| Sale | 2026-05-04 | Ridge | 592,046.06 | 757,965.38 | 6.4976 |
| Sale | 2026-05-04 | Random Forest | 973,178.67 | 1,328,250.07 | 10.2373 |
| Rent | 2026-04-24 | Baseline | 2,655.83 | 3,576.94 | 10.1990 |
| Rent | 2026-04-24 | Ridge | 2,078.09 | 2,886.99 | 8.3222 |
| Rent | 2026-04-24 | Random Forest | 3,348.74 | 4,486.50 | 13.8293 |

Ridge beats the official baseline on these synthetic test splits: the saved improvement figures are **36.5052% for sale** and **21.7537% for rent**, with `beats_baseline: true` for both. Random Forest has higher MAE than the baseline for both transaction types in this run. This is evidence about one seeded simulation and chronological split only; it does not establish accuracy on real properties or future markets. The UI labels single-property estimates “Indicative estimate, not a valuation.”

## Lead-scoring method and limits

Scoring is intended to use information available at enquiry time only: source, budget relative to asking amount (clipped to 0.6–1.3 and median-imputed), first-response hours (capped at 48), transaction type, and property type. Outcome and later pipeline activity are excluded as features. Only Won/Lost enquiries supply labels; the labelled cohort is split chronologically 80/20 and a logistic regression is used when there are at least 30 Won and 30 Lost examples. Otherwise, a transparent rule-based fallback is shown instead of calling it machine learning. The app reports accuracy, ROC-AUC, and test-set base-rate accuracy, and lists up to three contributing factors as **associations, not causes**.

These scores are learned from synthetic outcomes generated by simulated rules. The page therefore describes them as recovering those rules; they are not validated predictions of real client behaviour, and should not be used to rank or reject real people.

## AI features and external model use

- **Listing descriptions:** only non-personal property fields and user-supplied amenity text are sent to Gemini when both `GEMINI_API_KEY` and `GEMINI_MODEL` are configured. Otherwise, a deterministic template is used and labelled “Template draft (no AI model used).” Descriptions are drafts until a person approves them; the prompt asks the model not to invent unsupported features.
- **Natural-language search:** the deterministic parser runs first. When Gemini credentials and model are configured, Gemini may extract filters from the query. The resulting dictionary is validated against an allowlist and feeds normal SQLAlchemy filters; unknown keys and invalid values are discarded. User or model text is not executed as SQL.

Gemini is the only optional external model integration. Keep API credentials in environment variables; do not commit `.env`.

## Setup, running, testing, and seeding

Use Python 3.12. Create and activate a virtual environment, install dependencies, seed the demo database, then run the server. Commands below use PowerShell on Windows and a POSIX shell on macOS/Linux.

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m propdesk.seed --reset
python -m flask --app wsgi run --debug
```

In a second activated terminal, run the tests:

```powershell
python -m pytest -q
```

If PowerShell blocks activation, use the environment's interpreter directly, for example `\.venv\Scripts\python.exe -m flask --app wsgi run --debug`.

### macOS / Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m propdesk.seed --reset
python -m flask --app wsgi run --debug
```

In a second activated terminal:

```bash
python -m pytest -q
```

The app is then available at `http://127.0.0.1:5000`. The seed command rebuilds the local database and synthetic CSV exports. By default, the SQLite database is stored under the Flask instance folder. Set `DATABASE_URL` to use another SQLAlchemy database URL; set `AS_OF_DATE` to change the business date. `AUTO_SEED=1` seeds a database on startup only when it is empty.

To enable Gemini, configure `GEMINI_API_KEY` and `GEMINI_MODEL` in your local environment (or an untracked `.env` file). The app works without them. For development, configure a private `SECRET_KEY` through the environment.

## Deployment on Render

The repository includes `render.yaml` for a free Render web service. It installs `requirements.txt`, starts Gunicorn with one worker and four threads, sets production configuration, uses `AUTO_SEED=1`, and supports optional Gemini environment variables. Create a Render Blueprint from the repository, then provide `GEMINI_API_KEY` and `GEMINI_MODEL` only if you want Gemini features.

The free service sleeps after a period of inactivity, so the first visit after idle can take time. The demo database is rebuilt from seed data at startup; changes made while using the hosted demo are not durable and may be lost on restart. There are no migrations or persistent-database setup in this demo configuration. It is a public demo without login, so do not enter private or real client information.

## Limitations and future work

- The data, labels, localities, outcomes, and pricing patterns are simulated. Results may reflect generator rules rather than real market behaviour.
- The demo has no authentication, roles, audit controls beyond enquiry stage history, or production-grade privacy controls.
- SQLite and startup seeding suit a small demo; the hosted setup does not preserve user-entered changes.
- Gemini output can be imperfect. Description drafts require human approval, and search filters are shown so users can review what was understood.
- Lead-score factors are associations; the model is not a causal explanation or a real-world suitability assessment.
- A valuable next step is to validate the pricing and lead-scoring methods on appropriately consented, real, anonymised deals, with careful privacy review and a genuinely held-out time period. Until then, treat outputs as demonstrations only.

## Links
- Live demo: https://propdesk-real-estate.onrender.com/
- GitHub repository: https://github.com/Praluvsood/Propdesk-real-estate

