# Sentinel architecture

Sentinel observes the outputs of a deployed credit-scoring or fraud model, computes
drift and fairness metrics on rolling windows, evaluates policy rules and keeps a
hash-chained audit trail. It never needs access to the model internals.

![Components](components.png)

![Data flow](dataflow.png)

![Entity-relationship diagram](erd.png)

## 1. Components

| Component | Location | Responsibility |
|---|---|---|
| Database | db/schema.sql, Docker (TimescaleDB on PostgreSQL) | Stores models, decisions, metric snapshots, rules, alerts and the audit log. The schema is applied on a fresh volume. |
| API | backend/app/main.py, metrics_api.py, governance_api.py | FastAPI service, version 0.5.0. Routes are listed in docs/api-reference.md. |
| Ingestion | main.py, upload.py, store.py, hashing.py, schemas.py | Validates decision records (JSON API, CSV or JSON upload up to 50 MB), hashes each record and stores it. |
| Windows | window.py, window_ks.py | Count-based rolling windows with a fixed baseline. |
| Drift metrics | drift.py | PSI (10 bins, epsilon 1e-4) and the KS statistic; refuse windows below 30 rows (InsufficientData). |
| Fairness metrics | fairness.py | Demographic parity difference (DPD); a group with fewer than 30 rows in a window makes the value undefined. |
| Metric runner | runner.py | Replays a model's stored decisions through the windows and writes metric snapshots. |
| Policy engine | rules.py, evaluator.py, alerting.py | Rules compare a metric series with a threshold; the evaluator finds breach episodes; alerting stores alerts and recoveries. |
| Audit log | audit.py | Append-only, SHA-256 hash chain, verified end to end on request. |
| Dashboard | frontend/src (App, MetricsView, AlertsView, RulesView, AuditView, api.js, components.jsx) | React 18 and Vite; metrics, alerts, rules and audit views. |

## 2. Data flow

1. A model is registered (POST /api/v1/models).
2. Decision records arrive through POST /api/v1/decisions or the upload endpoint.
   Each record is hashed; a record already stored for the same model is not stored
   twice (index on model_id and record_hash).
3. POST /api/v1/models/{id}/metrics/run replays the stored decisions through
   baseline and rolling windows (parameters: baseline, window, step), replaces the
   model's metric snapshots, and writes one audit entry that carries a digest of the
   snapshots. By default it then evaluates the model's rules.
4. The evaluator reads each enabled rule's series and finds breach episodes: a
   breach must persist for the rule's number of consecutive windows before an alert
   is raised. One alert is raised per episode; the window where the metric recovers
   is recorded on that alert, and a later breach starts a new episode.
5. A reviewer moves an alert through open, acknowledged and resolved. Every rule
   change, alert and metric run writes an audit entry.
6. GET /api/v1/audit/verify recomputes the whole chain and reports the first entry
   that does not match.

## 3. Data model

Tables (see erd.png, which shows the main columns; policy_rules.rationale and alerts.recovered_window_end were added after the diagram was drawn): model_registry, ingest_batches, decision_records,
metric_snapshots, policy_rules, alerts, audit_log.

Enumerations: model_kind (credit, fraud), ingest_source (api, csv, json, sim),
metric_kind (psi, ks, dpd, eod), rule_comparator (gt, gte, lt, lte),
severity_level (info, warning, critical), alert_state (open, acknowledged,
resolved), audit_entry_kind (decision, metric, alert, rule_change).

Rules are soft-deleted (deleted_at), so alerts keep pointing at the rule that raised
them. Audit rows outlive the model registry.

## 4. Audit trail

Each entry stores prev_hash and entry_hash, where entry_hash is the SHA-256 of the
previous hash, time, model, type, reference and payload. Writes take a database
advisory lock so the chain stays linear, and database triggers reject UPDATE,
DELETE and TRUNCATE on the audit table. The tamper tests detect modified and deleted
entries; the limits of a chain that is stored in the same database it protects are
documented in docs/update7-notes.md.

## 5. Design decisions

| Decision | Reason |
|---|---|
| Count-based windows, not time-based | Accepted for v0.1; keeps window size, and so metric noise, under control. |
| One alert per breach episode, with recovery recorded | Avoids alert floods; the later detections are still visible as new episodes. |
| Persistence on every rule | A breach must last several windows before it alerts. |
| Rules carry a rationale field | The threshold choice is documented; an alert is a signal for human review, not a verdict. |
| Metric snapshots are replaced on each run | A run is a reproducible replay of the stored decisions; the audit entry holds a digest. |
| Window size is part of every drift rule | The noise floor of PSI and DPD depends on it (docs/requirements.md, R-1 to R-3). |

## 6. Validation

| Component | Evidence |
|---|---|
| PSI | docs/psi-validation.md (hand-computed example) |
| KS | docs/ks-validation.md |
| DPD | docs/fairlearn-validation.md (checked against Fairlearn) |
| Detection quality | docs/evaluation/results.md and docs/evaluation/sensitivity/results.md |
| Dashboard | docs/accessibility-checklist.md, docs/contrast-results.md, docs/lighthouse-results.md |

## 7. Limits

Sentinel is a research prototype on public or synthetic data and does not certify
compliance with any regulation. The formal evaluation covers the German Credit model
only; the fraud model is not evaluated and its PSI behaviour is unexplained
(docs/fraud-psi-diagnostics.md). Details: docs/requirements.md.
