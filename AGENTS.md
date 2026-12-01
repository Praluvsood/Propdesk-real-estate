# AGENTS.md — rules for Codex working on PropDesk

PropDesk is a real-estate management + analytics web app (Python/Flask/SQLite) built as an MSBA portfolio project.
**Read `docs/SPEC.md` before doing anything. It is the single source of truth.** If the code and the spec disagree, the spec wins. If the spec is ambiguous or seems wrong, STOP and ask; do not guess.

## Working rules
1. Do ONE module per task, exactly as named in the prompt. Do not start the next module.
2. Before editing, inspect the existing files. Do not rewrite working code. Make the smallest change that satisfies the task.
3. After every task: run `python -m pytest -q` and show the real output. Never claim tests passed without running them. Never delete, skip or weaken a test to make it pass. If a test and the spec disagree, tell me.
4. Do not add dependencies beyond `requirements.txt` without asking.
5. No network calls in tests. No real personal data anywhere. No secrets in code; read them from environment variables. Never print or commit `.env`.
6. Money is stored as integer rupees. Never use floats for money columns.
7. All "today" logic must call `get_as_of()` (reads `AS_OF_DATE`, default 2026-12-01). Never call `date.today()` in business logic.
8. Put every KPI formula in `propdesk/kpi.py` (pure functions) and reuse it from pages. Do not duplicate formulas in routes or templates.
9. Never execute SQL or code produced by an AI model. AI output is only ever parsed into a validated dict of allowed filter fields.
10. Never invent results. Model metrics shown in the UI or docs must come from the actual evaluation run.
11. Every page shows the banner: "Demo data is synthetic. No real clients or transactions."
12. Explain briefly what you changed (files, functions, why) at the end of each task, in plain language for a beginner.

## Commands
- Create/refresh the database with demo data: `python -m propdesk.seed --reset`
- Run the app: `python -m flask --app wsgi run --debug`
- Tests: `python -m pytest -q`
