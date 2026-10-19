# Integration progress note (Update 4)

How the Sentinel modules connect today, what is not connected yet, and the design
decisions made on the way. Status at the end of Update 4.

## 1. Data flow today

~~~
 CSV / JSON file ----> POST /api/v1/decisions/upload --+
 JSON list      ----> POST /api/v1/decisions ----------+
                                                       v
   schemas.py (DecisionRecord)  <-- upload.py parses and rejects bad rows
                                                       |
                                                       v
   store.py: check model is registered -> SHA-256 record_hash per record
             -> skip duplicates -> ONE transaction:
                ingest_batches row + decision_records rows
                                                       |
                                                       v
   TimescaleDB: model_registry, ingest_batches, decision_records (hypertable)
                                                       |
                        read by tools/ scripts (not by the API yet)
                                                       v
   drift.py     psi_numeric / psi_categorical / ks_two_sample
   window.py    RollingPsi, RollingFeatureMonitor     (incremental PSI)
   window_ks.py RollingKs                             (sorted-window KS)
   fairness.py  demographic_parity_difference, dpd_from_records
~~~

## 2. What is connected and verified

| Link | How it is exercised | Evidence |
|------|--------------------|----------|
| API -> validation -> store -> database | integration tests against a real TimescaleDB (also in CI) | `tests/test_ingestion_db.py`, `tests/test_upload_api.py`, `tests/test_duplicates.py` |
| Upload parsing -> store | CSV/JSON files with bad rows: valid rows stored, bad rows reported by row number | `tests/test_upload_parse.py` |
| Stored decisions -> PSI | `tools/run_psi.py` reads decisions from the database and runs PSI per feature | `docs/psi-validation.md` |
| Stored decisions -> demographic parity | `tools/run_dpd.py` reads `decision_outcome` and `protected_attrs` and reports DPD per attribute | run output in Status Report 4 |
| Batch metric <-> rolling metric | after every single update the rolling result equals the batch function on the same window | `tests/test_window.py`, `tests/test_ks.py` |
| KS <-> reference implementation | `tools/check_ks_vs_scipy.py` (SciPy used only as a reference) | run output in Status Report 4 |

All metric modules are written against plain Python values (lists of numbers, dicts)
and return frozen result objects (`PsiResult`, `KsResult`, `DpdResult`). They do not
import the web layer or the database layer, which is why they can be tested without
either and called from the API, a scheduler or a script later.

Conventions shared by every metric, so the modules can be combined:
- too little data raises `InsufficientData` (never a number that means nothing);
- missing values (`None` / NaN) are left out and reported as a fraction or a count;
- minimum sizes are named constants (`MIN_WINDOW = 30`, `MIN_GROUP_SIZE = 30`);
- results carry the sample sizes they were computed from.

## 3. What is NOT connected yet

- **The API does not call any metric.** Metrics run only from `tools/` scripts and tests.
- **Metric results are not stored.** The schema has tables for metrics, rules and alerts
  (Update 2), but nothing writes to them yet.
- **The rule engine does not read metric results.** The rule syntax and the `PolicyRule`
  model with its validation exist; nothing evaluates a rule against a PSI/KS/DPD value.
- **No audit-log writes and no hash chain yet.** Records carry a `record_hash`, but the
  audit log table is not written when decisions are ingested or when a rule fires.
- **No trigger.** Nothing recomputes the metrics when a batch arrives or on a schedule.
- **Rolling metrics are numeric only.** Categorical features use the batch
  `psi_categorical`; there is no rolling version of it.
- **No dashboard.** Planned for Update 5.

## 4. Design decisions made in Update 4

| Decision | Why |
|----------|-----|
| Duplicate = same `model_id` and same `record_hash` (or a repeat inside one request); skipped and counted; 409 if every record is a duplicate | The Kaggle fraud sample contained exact duplicate rows (19 of 10,000 in the sample; 18 of 1,997 in the CSV demo) and re-running a loader double-loaded German Credit. A non-unique index on `(model_id, record_hash)` keeps the check fast. |
| No unique index on `record_hash` | Data stored before this change already contains duplicates, so creating the index would fail. Two identical uploads sent at the same moment could therefore still both insert; known limitation. |
| Count-based window (the last N records) | Simple, deterministic, easy to test exactly against the batch function. A time-based window (the last 24 hours) is a later option. |
| Rolling PSI keeps bin counts, not the values | The baseline is binned once; each update changes two counts, so the cost of an update does not grow with history. |
| Rolling KS keeps a sorted list | KS needs the values. Insert and removal are by binary search; D is still one merge pass, O(baseline + window) per result. Cheaper per update than recomputing from raw values, but not constant-time. |
| KS p-value is the asymptotic formula with Stephens' correction | Pure Python, no SciPy dependency; checked against SciPy (see `docs/ks-validation.md`). |
| DPD leaves out groups with fewer than 30 records and reports them | A rate from a handful of records is noise and would dominate the maximum. |
| DPD needs at least two usable groups, otherwise `InsufficientData` | "0" would wrongly suggest "perfectly fair". |

## 5. Window size matters (finding)

Even with no drift at all, PSI computed from few records is inflated. With 10 bins and a
baseline of 2,000 records, the average PSI for identical distributions is about 0.11
for a window of 100 records but about 0.02 for 500 (`test_small_windows_overstate_drift_because_of_sampling_noise`).
A window of 100 can therefore show "moderate drift" (PSI above 0.1) that is only
sampling noise. Practical consequence: use windows of several hundred records for
PSI, and when alert thresholds are set (rule engine, later update) they have to take
the window size into account. KS is less affected because it reports a p-value that
accounts for the sample sizes, but with very large windows a tiny, harmless D becomes
"significant", so D is reported together with p.

## 6. Performance

| Measurement | Result | Where |
|-------------|--------|-------|
| NFR-01: 10,000 fraud-sample records through the API (JSON) | 4.66 s against a 60 s target | `tools/load_fraud.py` |
| Rolling PSI vs full recomputation, 5,000 updates, window 500 | 0.056 s vs 9.119 s (164x), results identical | `tools/bench_window.py` |

The benchmark compares an update-by-update refresh of PSI; the "full" side also
re-sorts and re-bins the baseline every time, because that is what the batch function
does, so part of the speed-up comes from not repeating that work.

## 7. Next integration steps (Update 5, v0.1 prototype)

1. A small runner that, for a model, reads its decisions ordered by `decided_at`, feeds
   a `RollingFeatureMonitor` (and `RollingKs` for the score), and writes the results to
   the metrics table.
2. An endpoint that returns the latest metric results for a model.
3. A minimal dashboard page that calls it.
4. Connect the rule engine to the stored metric results (first rule: PSI above a
   threshold on a feature), and write the alert and the audit-log entry.

## 8. How to run what exists

~~~
cd backend
.venv\Scripts\python.exe -m pytest -q -rs                         # all tests (database needed for the DB ones)
cd ..
backend\.venv\Scripts\python.exe tools\run_psi.py                 # PSI on stored German Credit decisions
backend\.venv\Scripts\python.exe tools\run_dpd.py                 # demographic parity on stored decisions
backend\.venv\Scripts\python.exe tools\bench_window.py            # rolling vs full recomputation
backend\.venv\Scripts\python.exe tools\check_ks_vs_scipy.py       # KS against SciPy
backend\.venv\Scripts\python.exe tools\load_fraud.py --rows 10000 # NFR-01 timing (API must be running)
~~~
