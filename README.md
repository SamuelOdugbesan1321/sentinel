# Sentinel

A real-time AI governance and monitoring platform for credit scoring and fraud
detection models in financial institutions (Senior Capstone Project, Indiana University).

Sentinel observes the outputs of a deployed model (features, score, decision, timestamp,
protected-attribute proxies), computes drift and fairness metrics on rolling windows,
evaluates configurable policy rules, raises alerts that a human reviews, and keeps a
hash-chained audit trail. It does not need access to the model internals.

Status: **v1.0, final submission** (Project Status Update 10).

## Main results

Evaluated on the German Credit data (1,000 decisions) with injected drift and injected
bias, deterministic seeds and Wilson 95% intervals. Full analysis: docs/results-analysis.md.

- **SC-1 (drift of at least 0.5 SD): met for PSI > 0.25** at window 200 and 400 rows
  (baseline 300): recall 100%, no false alert in 100 null runs. At window 200 it needs a
  baseline of at least 200 rows. **Not met for PSI > 0.10** at any tested window: the
  threshold lies inside the noise floor of PSI on small windows.
- **SC-2 (subgroup disparity of at least 0.10): not met at 0.10.** The noise of the
  demographic parity difference on 200-row windows is of the same size. Both limits are met
  from a realized disparity of about 0.27 (rule DPD > 0.20, window 200). A restated
  criterion is proposed in docs/requirements.md.
- **SC-3 (every rule breach raises an alert): met**, 46 rule-breach tests.
- **NFR-01 (10,000 records in 60 s): met**, mean 5.93 s over 10 runs.
- The window size is a stronger lever than the baseline size (docs/evaluation/).

## Repository layout

    backend/    FastAPI services (ingestion, drift, fairness, policy, alerts, audit) and tests
    frontend/   React dashboard (Vite): Metrics, Alerts, Rules
    db/         SQL schema (applied automatically on a fresh database volume)
    tools/      loaders, evaluation scripts, evidence and diagnostic tools
    docs/       requirements, architecture, API reference, user guides, evaluation results
    data/       benchmark datasets (git-ignored, see data/README.md)

## Quick start (Windows PowerShell)

Requirements: Docker Desktop, Python 3.11, Node.js (npm). The datasets are not in the
repository: download them as described in data/README.md.

1. Database (run from the repository root):

       docker compose up -d

2. Backend environment and tests (244 tests, all should pass):

       cd backend
       py -3.11 -m venv .venv
       .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
       .venv\Scripts\python.exe -m pytest -q
       cd ..

   If the `py` launcher is not on your PATH, replace the `py -3.11` command by the full path
   of Python 3.11, for example `& "C:\Users\<name>\AppData\Local\Programs\Python\Python311\python.exe" -m venv .venv`.
   The `python` command in `C:\Windows\System32` is only a Microsoft Store stub.

3. Start the API in its own terminal (no auto-reload; interactive docs at
   http://localhost:8000/docs):

       cd backend
       .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000

4. Load the two stand-in models (second terminal, repository root, API running):

       backend\.venv\Scripts\python.exe tools\load_german_credit.py
       backend\.venv\Scripts\python.exe tools\load_fraud.py --model-id fraud_creditcard_v1

5. Compute the rolling metrics:

       backend\.venv\Scripts\python.exe tools\run_metrics.py --model-id german_credit_v1 --baseline 300 --window 200 --step 50
       backend\.venv\Scripts\python.exe tools\run_metrics.py --model-id fraud_creditcard_v1 --baseline 2000 --window 500 --step 100

6. Dashboard (third terminal):

       cd frontend
       npm ci
       npm run dev

   Open http://localhost:5173. The dashboard has no login: the reviewer name is
   self-declared and is written to the audit log.
   The side navigation has four views: Metrics, Alerts, Rules and Audit.

7. Follow one alert from metric to audit entry, and run the audit-log tamper demo:

       backend\.venv\Scripts\python.exe tools\trace_alert.py --model-id german_credit_v1
       backend\.venv\Scripts\python.exe tools\tamper_demo.py

   Scripts that create demo rules or models add audit entries, and the audit log is
   append-only.

## Reproduce the evaluation

The evaluation needs the database and the German Credit model loaded (step 4), not the API
server. Results are deterministic: the same seeds give the same numbers.

    backend\.venv\Scripts\python.exe tools\evaluate_detection.py --seeds 30
    backend\.venv\Scripts\python.exe tools\evaluate_window_sensitivity.py --seeds 100
    backend\.venv\Scripts\python.exe tools\evaluate_baseline_sensitivity.py --seeds 100
    backend\.venv\Scripts\python.exe tools\analyze_success_criteria.py
    backend\.venv\Scripts\python.exe tools\export_api_reference.py

Output goes to docs/evaluation/ (results, raw trials, charts and success-criteria.md) and
docs/api-reference.md. Other evidence tools: tools\load_test.py --runs 10,
tools\contrast_check.py, tools\fairlearn_check.py, tools\fraud_psi_diagnostic.py.

## Documentation

| Document | Content |
|---|---|
| docs/requirements.md | requirements, success criteria, revisions R-1 to R-5 |
| docs/architecture.md | components, data flow, database design |
| docs/api-reference.md | all endpoints and schemas (generated) |
| docs/user-guide-compliance-officer.md | quick start for reviewers |
| docs/user-guide-data-scientist.md | configuration guide: metrics, windows, baselines, rules |
| docs/rule-syntax.md | policy rule specification |
| docs/results-analysis.md | analysis of the evaluation results |
| docs/evaluation/ | raw results, success-criteria verdicts, sensitivity runs |
| docs/psi-validation.md, ks-validation.md, fairlearn-validation.md | metric validation |
| docs/accessibility-checklist.md, contrast-results.md, lighthouse-results.md | accessibility checks |
| docs/update5-notes.md to update9-notes.md | notes per development stage |

## Scope and limitations

Sentinel is a research prototype. It uses only public or synthetic data and does not
certify compliance with any regulation (SR 11-7, EU AI Act, or otherwise).

- The evaluation uses one data set (German Credit, 1,000 rows) with injected drift and bias.
- The fraud model is not part of the formal evaluation: its PSI behaviour is not explained
  (docs/fraud-psi-diagnostics.md).
- The hash chain detects modification and deletion of stored entries but has two documented
  limits (docs/update7-notes.md); an external checkpoint is not implemented.
- The dashboard has no authentication, and it has no warning for windows that are too small.
- The baseline size was varied at one window size only; the number of PSI bins was not varied.