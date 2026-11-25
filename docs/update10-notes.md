# Update 10 notes (final)

Status of the final package at the end of Update 10. Dates are 2026.

## What the package contains

| Part | Where |
|---|---|
| Code | backend/, frontend/, tools/ |
| Documentation | README.md, docs/ (requirements, architecture, API reference, rule syntax, both user guides, results analysis) |
| Test evidence | backend/tests (244 tests), docs/evaluation/ (raw trials, tables, charts) |
| Usability material | docs/usability-review/ |
| Demonstration video and slides | linked in Report 10 |

## Work of this update

- Baseline-size sensitivity (tools/evaluate_baseline_sensitivity.py, docs/evaluation/baseline/): baselines 100, 200, 300 and 500 rows at window 200, 100 seeds.
- Requirement R-5 (baseline size) and R-6 (corrected restatement of SC-2). R-6 replaces the restatement proposed in R-4, which the data did not support.
- Final README, tested from a fresh clone: 244 tests pass in 48 s. The test found that the py launcher may be missing; the README now says what to do.
- Read-only Audit view in the dashboard (entry list, type filter, previous and entry hash, recorded values, button that verifies the chain), commit 5e77060.
- Usability review kit (docs/usability-review/): 21 tasks for two roles, feedback form, results template, answer key, 8 screenshots, two reviewer packs.

## Main results

- SC-1: met for PSI above 0.25 at windows of 200 and 400 rows (baseline 300). At window 200 the baseline must be at least 200 rows. PSI 0.10 is inside the noise floor and is not met at any tested setting.
- SC-2: not met at DPD 0.10. R-6 proposes a window-dependent restatement (realized DPD of at least 0.27 at window 200, at least 0.42 at windows 100 and 400, rule DPD above 0.20, persistence 3). It is proposed, not agreed by the instructor.
- SC-3: met (46 rule-breach tests). NFR-01: met (5.93 s mean, SD 0.67).
- The window size is a stronger lever than the baseline size.

## Known limitations

- One data set (German Credit). The fraud model is not formally evaluated and the cause of its PSI jump is not explained.
- Baseline size was tested at window 200 only. The number of bins was not varied.
- The dashboard has no small-window warning.
- The Audit view was added last and was not part of the Lighthouse run.
- The audit chain is stored in the database it protects. It does not detect a rewrite of the whole chain without an external checkpoint.
- Names on acknowledge and resolve actions are typed, not verified.
- Audit entry numbers have gaps: 3,681 entries for numbers 1 to 3703 (22 missing, 21 gaps, mostly single numbers that recur about every 181 entries). An entry is appended with a plain INSERT inside the caller's transaction; if that transaction is rolled back, the database sequence still advances, so a number is skipped and the row never exists. A deleted entry would break the chain, and verification returns ok, so the missing numbers were never part of the chain. Which caller rolls back was not identified. The chain cannot detect removal of the newest entries (see the docstring of verify_chain).
- Three screen and guide defects were found while preparing the screenshots and are not fixed yet, so that reviewers meet the screens as they are: the Computation panel shows default values next to stored values; the open-alert count in the navigation does not refresh; the alert card does not show who acknowledged it and when.
- The usability review has no results from outside users yet.

## Open items

- Usability review with outside readers; correct the guides and screens afterwards.
- Find which operation rolls back after appending an audit entry (optional).
- Agreement of the instructor on R-6.