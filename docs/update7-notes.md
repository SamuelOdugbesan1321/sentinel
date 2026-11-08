# Update 7 notes

Status: Update 7 (improve the artifact, tamper evidence, load tests, accessibility).

## Alert recovery and rationales
- The first non-breaching window after an alert is stored as recovered_window_end. A later breach creates a new alert. Evaluation is idempotent.
- New rules need a rationale of at least 10 characters. Rationale changes are written to the audit log. Older rules show "not recorded".

## Tamper evidence (tools/tamper_demo.py)
Detected: payload changed; payload changed with the entry's own hash recomputed; entry in the middle deleted; first entry deleted; forged entry with a wrong hash.
Not detected (known limits): newest entries deleted; a valid-looking entry appended by someone with database access. An external checkpoint (for example a published latest hash) would be needed. It is not built.

## Load tests (tools/load_test.py --runs 10, mean +- sample SD)
- Ingest 10,000 records: 5.93 +- 0.67 s (NFR-01, 60 s, met in every run); 1,703 +- 154 records/s
- Metrics run (608 snapshots): 0.98 +- 0.10 s
- Rule evaluation: 0.159 +- 0.021 s first, 0.135 +- 0.014 s repeat (no new alerts)
- Audit append: 74.3 +- 8.6 entries/s
- PSI full 19.07 +- 0.39 s vs incremental 0.140 +- 0.015 s (137 +- 14 times faster)
- Machine: Windows 10, 8 logical CPUs, Python 3.11.9. No target was violated, so nothing was optimized.

## Dashboard
Metrics, Alerts and Rules views; ARIA tabs with keyboard navigation; skip link; text and symbol status; paging; collapsible side navigation.

## Accessibility
tools/contrast_check.py: 38 checks, 0 failed (measured on CSS tokens, not rendered pixels). See docs/accessibility-checklist.md for the manual log and known gaps.

## Fraud PSI diagnostic
tools/fraud_psi_diagnostic.py is read-only. Clock time did not explain the large fraud PSI. The cause is not found. The stored fraud snapshots (2,790 rows, 93 windows) have an undocumented provenance, and no audit entries exist for fraud_creditcard_v1 runs.

## Open items
External checkpoint (stretch); Fairlearn DPD validation; FR-10 and PSI levels; dataset licences; recompute fraud snapshots with documented parameters in Update 8.