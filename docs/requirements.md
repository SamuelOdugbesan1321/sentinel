# Sentinel requirements (revised after the Update 8 evaluation)

Source of truth for IDs: Project Status Report 1, Appendix A. This file records
the requirements the evaluation touched and the revisions made after the results.

## Original requirements (unchanged wording)

| ID | Requirement |
|----|-------------|
| FR-06 | Compute PSI against a baseline window |
| FR-07 | Compute the KS statistic |
| FR-08 | Allow configurable window size and sensitivity for drift detection |
| FR-09 | Compute demographic parity difference (DPD) |
| FR-10 | Compute equalized odds difference on rolling windows (when true labels are available) |
| FR-11 | Update metrics incrementally |
| NFR-01 | Ingest 10,000 records within 60 seconds |

| ID | Success criterion |
|----|-------------------|
| SC-1 | Drift detection on injected shifts of at least 0.5 SD: recall of at least 90% within 2 windows; false-positive rate of at most 5% over at least 30 no-drift runs |
| SC-2 | Fairness detection on an injected subgroup disparity of at least 0.10: recall of at least 90%; false-positive rate of at most 5% |
| SC-3 | Policy engine: 100% of rule breaches in the test suite produce an alert |

## Revision R-1 (refines FR-08, applies to FR-06 and FR-07 thresholds)

Finding (docs/evaluation/sensitivity/results.md): with a baseline of 300 rows and
10 bins, the PSI of two samples from the same distribution is not zero. This noise
floor falls roughly as 1 / window size, so a fixed threshold means different things
at different window sizes.

Revised requirement:
1. A drift rule on PSI SHALL be created together with a window size.
2. The default PSI levels remain: below 0.10 stable, 0.10 to 0.25 moderate,
   above 0.25 significant.
3. PSI 0.25 is the recommended alert threshold for windows of 200 rows or more
   (baseline 300, 10 bins).
4. PSI 0.10 SHALL be treated as a watch level only. It sits inside the noise floor
   at windows below about 400 rows, and even at 400 rows a no-drift run of about
   19 windows still raised a false alert in roughly 11 to 15% of runs.
5. For windows smaller than 200 rows the system SHOULD show a small-window warning
   next to the metric (see docs/user-guide-data-scientist.md).
6. Detection delay grows with window size; a larger window lowers false alerts but
   delays detection. The window size is therefore a documented trade-off, not a default.

## Revision R-2 (refines FR-09 and SC-2)

1. The default DPD alert threshold is 0.20. 0.10 lies inside the noise floor at
   small windows.
2. A group with fewer than 30 rows in a window makes DPD undefined for that window
   (MIN_GROUP_SIZE = 30). For age_group this happened in 41% of 200-row windows.
   Undefined windows are recorded, not silently skipped.

## Revision R-3 (refines SC-1)

SC-1 is evaluated per window size. The false-positive rate of "at most 5% over at
least 30 no-drift runs" is stated per run and depends on the number of windows in
the run: more windows give more chances for a false alert. Reported results state
the window size, the number of windows per run, and the masked-detection count
(a later shift hidden by an earlier open alert, since one alert is raised per
breach episode).

## Known limits

- Evaluation uses German Credit only; the fraud model is not formally evaluated.
- The cause of the fraud PSI jump is unexplained.
- Baseline-size sensitivity has not been tested.
- Only one model is evaluated.
