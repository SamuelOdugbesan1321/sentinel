# Update 5 notes: stored metrics, API and first dashboard

## What was added
- `backend/app/runner.py`: replays a model's stored decisions in time order. The first
  `baseline` decisions are the reference period; the rest go through `RollingFeatureMonitor`
  (PSI per numeric feature), `RollingKs` (prediction score) and a demographic parity check
  per protected attribute. A snapshot row is written every `step` records once the window is
  full, so partial windows are never reported. Rerunning replaces the model's snapshots.
- `backend/app/metrics_api.py`: `GET /api/v1/models`, `GET /api/v1/models/{id}/metrics/targets`,
  `GET /api/v1/models/{id}/metrics?metric=&target=`, `POST /api/v1/models/{id}/metrics/run`.
- `frontend/src/App.jsx`: read-only dashboard (model picker, latest values table, trend chart
  with an accessible table alternative, recompute form). PSI shows the conventional 0.10 and
  0.25 levels as reading aids only; nothing raises an alert.
- `tools/run_metrics.py` (command-line runner) and `tools/check_label_rate.py`.
- Tests: 141 pass locally (127 before, plus 5 runner and 9 API tests).

## Run it
    backend\.venv\Scripts\python.exe tools\run_metrics.py --model-id fraud_creditcard_v1
    cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
    cd frontend; npm install; npm run dev     (open http://localhost:5173)

## Stored results (replayed historical data, stand-in models)
| Model | Baseline / window / step | Snapshot rows |
|---|---|---|
| fraud_creditcard_v1 (10,000 decisions) | 2000 / 500 / 100 | 2,280 (PSI x 30 features, KS x 1, 76 each) |
| german_credit_v1 (1,000 decisions) | 300 / 200 / 50 | 106 (PSI x 7, KS, DPD sex and age_group) |

## Observation: PSI step change on the fraud sample
V1, V3, V12, V14 and others show PSI near 0 for the first windows, then a jump to 1.3 to 2.0
(V1 highest 2.068). The KS statistic on the score stays between 0.049 and 0.184.
`tools/check_label_rate.py` shows the share of fraud labels per block of 500 decisions
(12.0%, 6.6%, ... 2.0%, then 15.8% in block 10, then 1.6% to 5.6%). The fraud share goes back
to baseline-like levels after block 10 while PSI stays high, so the class mix alone does not
explain the jump. The cause is not established. It should not be read as production drift:
the data is a replayed, enriched sample (4.9% fraud). Next check: PSI per true label, and a
split by day.

## Limits
Count-based windows only; DPD only where protected attributes exist (German Credit); no
thresholds, alerts, authentication or audit-log writes yet; the policy engine does not read
the stored metrics; the dashboard is read-only apart from the recompute form.