# Sentinel configuration guide for data scientists

This guide covers connecting a model, sending its decisions, choosing window
parameters and writing rules. Exact field lists are in docs/api-reference.md (generated
from the API); rule fields are in docs/rule-syntax.md; the reasons for the window
guidance are in docs/requirements.md (R-1 to R-3) and docs/evaluation/.

All examples use PowerShell and the API on http://localhost:8000.

## 1. Start the system

    docker compose up -d
    cd backend
    .\.venv\Scripts\Activate.ps1
    uvicorn app.main:app --port 8000

The dashboard (optional): `cd frontend`, `npm run dev`, then open http://localhost:5173.
Interactive API pages are served by FastAPI at http://localhost:8000/docs.

## 2. Register a model

A model must be registered before its decisions are accepted.

    $base = "http://localhost:8000/api/v1"
    $model = @{ model_id = "my_model_v1"; display_name = "My credit model"; model_type = "credit"; version = "1" } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "$base/models" -ContentType "application/json" -Body $model

model_type is credit or fraud. Registering an id that exists returns HTTP 409.

## 3. Send decisions

Each decision record has:

| Field | Required | Meaning |
|---|---|---|
| model_id | yes | Registered model |
| decided_at | yes | Time of the decision (ISO 8601 date-time) |
| features | yes | Object of input features; PSI and KS targets are its keys |
| prediction_score | yes | The model's score |
| decision_outcome | yes | Integer outcome of the decision |
| true_label | no | Known true outcome, when available |
| protected_attrs | no | Object of protected attributes (for example sex, age_group); DPD targets are its keys |

### 3.1 JSON through the API

    $records = @(@{ model_id = "my_model_v1"; decided_at = "2025-01-01T10:00:00Z"; features = @{ age = 34; credit_amount = 2500 }; prediction_score = 0.82; decision_outcome = 1; true_label = 1; protected_attrs = @{ sex = "F" } })
    $body = ConvertTo-Json -InputObject $records -Depth 5
    Invoke-RestMethod -Method Post -Uri "$base/decisions" -ContentType "application/json" -Body $body

The answer (HTTP 202) holds batch_id, accepted and duplicates. A record that is already
stored for the same model is counted as a duplicate and not stored again.

### 3.2 File upload (CSV or JSON, up to 50 MB)

    curl.exe -X POST "http://localhost:8000/api/v1/decisions/upload?model_id=my_model_v1" -F "file=@decisions.csv"

CSV layout: the first row is the header.

- Required columns: decided_at, prediction_score, decision_outcome.
- Optional: true_label.
- A column named attr_<name> is stored in protected_attrs as <name>.
- Every other column is stored in features.
- Empty cells become null; cells that look like numbers become numbers.
- A model_id column is optional but must match the model_id in the URL.

JSON layout: a list of records as in 3.1 (model_id may be left out), or an object
{"records": [...]}.

A bad row is rejected with its row number and the other rows are still stored. The
answer lists accepted, rejected, duplicates and up to 50 errors. A file that cannot be
used as a whole is refused: HTTP 415 for a file type other than .csv or .json, 413 for a
file above 50 MB, 422 for an unusable file (missing columns, invalid JSON, no rows).

## 4. Compute metrics

    Invoke-RestMethod -Method Post -Uri "$base/models/my_model_v1/metrics/run?baseline=300&window=200&step=100"

| Parameter | Default | Meaning |
|---|---|---|
| baseline | 2000 | Number of first rows used as the reference distribution (minimum 30) |
| window | 500 | Rows per rolling window (minimum 30) |
| step | 100 | Rows the window moves each time (minimum 1) |
| evaluate | true | Also check the model's rules after the run |

A run replays all stored decisions of the model, replaces its previous metric snapshots
and writes one audit entry. A run that cannot be computed returns HTTP 422 with the
reason.

Metrics per target:

| Metric | Target | Notes |
|---|---|---|
| psi | a feature name, or the score | 10 bins; windows below 30 rows are refused |
| ks | prediction_score, or a feature | Snapshots also carry a p-value |
| dpd | a protected attribute | Undefined for a window when a group has fewer than 30 rows |
| eod | a protected attribute | Needs true labels |

Read series with GET /api/v1/models/{id}/metrics?metric=psi&target=age&limit=500 and the
list of available series with GET /api/v1/models/{id}/metrics/targets.

## 5. Choose the window size before you choose thresholds

Metric values on unchanged data are not zero. The PSI noise falls roughly in proportion to one over
the window size; the DPD noise falls more slowly (mean peak 0.167, 0.131 and 0.097 at 100, 200 and 400 rows). A threshold therefore means something different at each window size.
The evaluation (docs/evaluation/sensitivity/results.md) used baseline 300, 10 bins and
windows of 100, 200 and 400 rows:

| Setting | Guidance |
|---|---|
| PSI 0.25 | Recommended alert level from 200 rows per window |
| PSI 0.10 | Watch level only: inside the noise floor below about 400 rows, and still a false alert in about 11 to 15% of no-drift runs at 400 rows over about 19 windows |
| DPD | Use 0.20; 0.10 lies inside the noise floor at small windows |
| Small groups | A group below 30 rows makes DPD undefined for that window (age_group: 122 of 300 random 200-row windows, 41%, in docs/fairlearn-validation.md; sex at window 100: defined in 21.9 of 25 windows per trial on average) |
| Window size | A larger window lowers false alerts and delays detection; choose it knowingly |
| Baseline | At window 200, PSI 0.25 needs a baseline of at least 200 rows (false alerts in 22% and 18% of null runs at 100 rows, 1% and 0% at 200 rows). A larger baseline lowers the PSI noise but does not make PSI 0.10 usable (46% at 500 rows); the window is the stronger lever |

The dashboard does not yet show a small-window warning. To find the noise floor of your
own model, run the metrics over a period you know to be stable and read the Highest
column in Latest values; set the threshold clearly above it. The defaults of the run
endpoint (baseline 2000, window 500) are for larger data sets; German Credit has 1,000
rows, so use a baseline and window that fit, such as the baseline 300 and window 200
above.

## 6. Write rules

A rule breaches in a window when metric_value comparator threshold is true; an alert is
raised after persistence consecutive breaching windows.

    $rule = @{ name = "Age drift above 0.25"; metric = "psi"; target = "age"; comparator = "gt"; threshold = 0.25; persistence = 2; severity = "warning"; created_by = "data_scientist"; rationale = "PSI 0.25 is the significant-shift level and is outside the noise floor at 200-row windows" } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "$base/models/my_model_v1/rules" -ContentType "application/json" -Body $rule

| Field | Meaning |
|---|---|
| comparator | gt, gte, lt or lte |
| threshold | Number, 0 or more; ks, dpd and eod must also be 1 or less |
| persistence | Consecutive windows that must breach; 1 or more, default 1 |
| severity | info, warning or critical |
| rationale | Required; why this threshold, for this model and window size |
| enabled | Default true |

PATCH /api/v1/rules/{id} may change name, comparator, threshold, persistence, severity,
enabled and rationale. Metric, target and model identify the rule and cannot change;
create a new rule instead. DELETE removes a rule from use and keeps it in the history.

Check the rules at any time:

    Invoke-RestMethod -Method Post -Uri "$base/models/my_model_v1/evaluate"

The answer counts rules_evaluated, alerts_created, alerts_existing and alerts_recovered.
One alert is raised per breach episode; the window where the metric recovers is recorded,
and a later breach opens a new alert.

## 7. Alerts and the audit trail

    Invoke-RestMethod "$base/models/my_model_v1/alerts?status=open&limit=20"
    Invoke-RestMethod -Method Patch -Uri "$base/alerts/<alert_id>" -ContentType "application/json" -Body (@{ status = "acknowledged"; by = "data_scientist" } | ConvertTo-Json)
    Invoke-RestMethod "$base/audit/verify"

Alert status is open, acknowledged or resolved; a change that is not allowed returns
HTTP 409, an unknown alert id HTTP 404. The audit log lists decisions, metric runs,
alerts and rule changes: GET /api/v1/models/{id}/audit?entry_type=alert&limit=50.
The dashboard shows the same entries in its Audit view, with a button that verifies the chain.

## 8. Reproduce the evaluation and the documentation

From the repository root, with the backend virtual environment:

    backend\.venv\Scripts\python.exe tools\evaluate_detection.py
    backend\.venv\Scripts\python.exe tools\evaluate_window_sensitivity.py
    backend\.venv\Scripts\python.exe tools\export_api_reference.py
    cd backend; pytest

The two evaluation scripts write their tables, CSV files and charts under
docs/evaluation/. Options of both scripts: --model-id (default german_credit_v1), --seeds (default 30 for evaluate_detection, 100 for evaluate_window_sensitivity), --features (default age,credit_amount), --group (default F, the group whose positive outcomes are reduced) and --out (output folder). The test suite is in
backend/tests.

## 9. Limits

- The formal evaluation covers German Credit only; the fraud model is not evaluated.
- Baseline size was tested at a window of 200 rows only (docs/evaluation/baseline/); the number of bins was not varied.
- Sentinel is a research prototype and does not certify compliance with any regulation.
