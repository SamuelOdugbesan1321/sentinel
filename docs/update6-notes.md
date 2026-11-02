# Update 6 notes: policy engine, alerts and audit log

Status Update 6 connects the metric pipeline to a policy engine: rules are stored,
evaluated against the stored metric snapshots, breaches raise alerts, and every
state change is recorded in a hash-chained audit log.

## What was added

| Part | File | What it does |
|---|---|---|
| Audit chain | `backend/app/audit.py` | `append_entry` (SHA-256 over previous hash + time + model + type + ref + payload; PostgreSQL advisory lock so concurrent writers cannot fork the chain) and `verify_chain` |
| Rule evaluation | `backend/app/evaluator.py` | Pure functions: `find_alerts`, `is_breach`, `build_message` |
| Database side | `backend/app/alerting.py` | Rule create/list/update/soft-delete, `evaluate_model`, alert list and status changes |
| API | `backend/app/governance_api.py` | Rules, evaluate, alerts, audit list, audit verify endpoints |
| Pipeline link | `backend/app/metrics_api.py` | `metrics/run` writes an audit entry (count + SHA-256 digest of the snapshots) and, unless `evaluate=false`, evaluates the model's rules |
| Demo | `tools/trace_alert.py` | Runs the pipeline on a stored model and prints metric snapshot -> rule -> alert -> audit entries |
| Schema | `db/schema.sql` | `alerts.window_end` plus a unique index on `(rule_id, window_end)`; the foreign key on `audit_log.model_id` was removed |

## Endpoints (API v0.5.0)

| Method and path | Purpose |
|---|---|
| `POST /api/v1/models/{id}/rules` | Create a rule (422 invalid, 404 unknown model) |
| `GET /api/v1/models/{id}/rules` | List active rules |
| `PATCH /api/v1/rules/{rule_id}` | Change name, comparator, threshold, persistence, severity or enabled |
| `DELETE /api/v1/rules/{rule_id}` | Soft delete |
| `POST /api/v1/models/{id}/evaluate` | Evaluate the model's enabled rules against stored snapshots |
| `GET /api/v1/models/{id}/alerts?status=` | Alert feed |
| `PATCH /api/v1/alerts/{alert_id}` | acknowledged or resolved (409 for a disallowed transition) |
| `GET /api/v1/models/{id}/audit?entry_type=` | Audit entries of a model, newest first |
| `GET /api/v1/audit/verify` | Recompute the whole chain |

## Design decisions

- **A breach is `value <comparator> threshold`.** An alert is raised when the breach has lasted `persistence` consecutive snapshots. A longer breach raises that one alert only; a window that does not breach resets the count (one alert per episode, to limit alert fatigue).
- **Re-evaluating is safe.** `(rule_id, window_end)` is unique and inserts use `ON CONFLICT DO NOTHING`, so the same window never alerts twice and a repeat creates no second audit entry.
- **Rule identity is fixed.** `metric`, `target` and `model_id` cannot be patched, because old alerts refer to the rule. Create a new rule instead. Deleting is a soft delete.
- **Every change is evidence.** Rule created/updated/deleted (with before and after values), alert raised (rule values, metric value, window, message) and alert status changes are audit entries. A patch that changes nothing writes nothing.
- **One summary entry per metrics run**, not one per snapshot (a run writes thousands of snapshots).
- **`audit_log.model_id` has no foreign key**, so audit history does not depend on registry rows.

## Evidence

- Tests: 141 -> 170 (29 new: 5 audit, 10 evaluator, 9 alerting, 5 API integration). The integration test follows a breach from stored metric through alert to its audit entry and checks the chain with `/audit/verify`.
- Hand-computed evaluator series: values `[0.05, 0.12, 0.13, 0.14, 0.05, 0.20, 0.30]` with `> 0.10` alert at windows [2, 6] (persistence 2), [1, 5] (persistence 1) and [3] (persistence 3).
- A concurrency test appends 80 entries from 8 threads and finds 80 distinct `prev_hash` values (no fork) and an intact chain.
- Demo on `german_credit_v1` (baseline 300, window 200, step 50; 106 snapshots): two demonstration rules raised two alerts: DPD of `sex` 0.1696 (> 0.10 for 3 windows, critical) and PSI of `age` 0.1347 (> 0.10 for 2 windows, warning). The audit chain verified as intact over 512 entries.

## Limits (stated openly)

- **No authentication yet.** `created_by` and `by` are self-declared text, so the log records who a client claimed to be, not a verified identity.
- **Tamper evidence is not tested yet.** `verify_chain` is tested on an untouched chain only. It cannot detect removal of the newest entries (nothing later points back to them). The database trigger blocks UPDATE and DELETE, but a database superuser could disable it. Tamper tests are planned for Update 7.
- **The audit chain is global and single-writer.** The advisory lock serialises every append; throughput under load is not measured yet.
- **Alerts keep a logical `snapshot_id`.** A later metrics run replaces snapshots with new ids (same `window_end`), so an old alert can point to a replaced snapshot. The audit entry keeps the value and window.
- **"Consecutive" means consecutive stored snapshots.** Gaps in time are not detected.
- **Evaluation runs on stored snapshots** (after a metrics run or on request), not on a live stream.
- **Small windows are noisy.** The German Credit demo alerts come from 200-record windows, so they show that the pipeline works, not that the model drifted or is unfair.
- **Not done yet:** rule/alert user interface, equalized odds, ADWIN, injected-drift evaluation of detection delay and false alarms (Update 8), load tests and accessibility work (Update 7).
- Test runs leave their audit entries in the development database (the log is append-only, so tests cannot remove them).