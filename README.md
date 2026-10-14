# Sentinel

A real-time AI governance and monitoring platform for credit scoring and fraud
detection models in financial institutions (Senior Capstone Project).

Sentinel observes the outputs of a deployed model (features, score, decision,
timestamp, protected-attribute proxies), computes drift and fairness metrics on
rolling windows, evaluates configurable policy rules, and keeps a hash-chained
audit trail. It does not need access to the model internals.

## Repository layout

    backend/    FastAPI services (ingestion, drift, fairness, policy, audit)
    frontend/   React dashboard (Vite)
    db/         SQL schema and database setup
    docs/       requirements, architecture diagrams, rule-syntax specification
    data/       benchmark datasets (git-ignored, see data/README.md)

## Scope and limitations

Sentinel is a research prototype. It uses only public or synthetic data and does
not certify compliance with any regulation (SR 11-7, EU AI Act, or otherwise).

## Status

Project Status Update 1 in progress: environment setup.

## Ingestion and PSI proof of concept (Status Update 3)

Requirements: Docker Desktop, Python 3.11.

1. Start the database (schema is applied automatically on a fresh volume):

       docker compose up -d

2. Create the environment and run the tests (28 original + 21 PSI tests):

       cd backend
       py -3.11 -m venv .venv
       .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
       .venv\Scripts\python.exe -m pytest -v

3. Start the API (interactive docs at http://localhost:8000/docs):

       .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000

4. In a second terminal, from the repository root, load the German Credit sample
   (1,000 decisions, needs data/credit/german.data):

       backend\.venv\Scripts\python.exe tools\load_german_credit.py

5. Verify in SQL:

       docker compose exec db psql -U sentinel -d sentinel -c "SELECT count(*), count(DISTINCT record_hash) FROM decision_records;"

6. Run PSI on the stored data (real split plus a labelled simulated shift):

       backend\.venv\Scripts\python.exe tools\run_psi.py

Endpoints: GET /health, POST /api/v1/models, POST /api/v1/decisions.
PSI hand-computed validation and edge cases: docs/psi-validation.md.
Not built yet: CSV/JSON upload, audit hash chain, other drift metrics.

## Update 4: upload, duplicates, rolling drift, KS, fairness

- Upload a CSV or JSON file of decisions: `POST /api/v1/decisions/upload?model_id=...`
  (details in the endpoint docs at `/docs`). Bad rows are reported by row number, rows
  already stored are skipped and counted as `duplicates` (409 if all are duplicates).
- Rolling-window PSI (`backend/app/window.py`) and KS test (`backend/app/drift.py`,
  `backend/app/window_ks.py`): see `docs/ks-validation.md` and `docs/psi-validation.md`.
- Demographic parity difference (`backend/app/fairness.py`), first fairness metric.
- How the modules connect and what is not connected yet: `docs/integration-notes.md`.
- Scripts: `tools/run_dpd.py`, `tools/bench_window.py`, `tools/check_ks_vs_scipy.py`,
  `tools/load_fraud.py`.
