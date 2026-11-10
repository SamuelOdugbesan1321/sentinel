# Update 8 notes: formal evaluation

Scripts and data: tools/evaluate_detection.py, backend/tests/test_rule_breach_suite.py, docs/evaluation/ (raw_trials.csv, summary.csv, results.md, config.json, three PNG charts).
Reproduce: `python tools/evaluate_detection.py --seeds 30` from the repository root with the backend virtual environment (matplotlib is needed for the charts only).

## Method
- Each trial bootstraps 1,000 rows from the real German Credit decisions (300 baseline, then a stream) with a fixed seed. From row 600 (stream position 300) a known shift is injected. Magnitude 0 is the null control.
- Drift: mean shift of `age` or `credit_amount` by 0, 0.25, 0.5, 1 and 2 standard deviations. Bias: share of the female group's positive outcomes flipped to negative (0, 0.1, 0.2, 0.3, 0.5), with the realized DPD reported.
- Rolling windows of 200 rows, step 50. Rules: PSI > 0.10 and > 0.25 with 2 consecutive windows; DPD > 0.10 and > 0.20 with 3 consecutive windows. The thresholds were fixed before the runs and not tuned on the results.
- The real `compute_snapshots` and `find_episodes` decide the alerts. 30 seeds per condition; seeds are shared across magnitudes (paired design).
- An alert from a window that contains at least one injected row is a true alert; any earlier alert and every alert in a null run is a false alert. Because of one alert per breach episode, a false alert before the onset that keeps breaching can hide the real detection; such runs are reported as "masked" and shown both ways.

## Main results (30 runs per row, 95% Wilson intervals in results.md)
- PSI > 0.25: 100% detection for shifts of 0.5 SD and larger on both features (90% at 0.25 SD for age, 100% for credit_amount); 0 false alerts in 30 null runs (upper bound 11%).
- PSI > 0.10: detection including masked runs is 100% at every magnitude, but 50% of null runs raise a false alert (mean peak PSI of null runs is 0.12 for 300 baseline rows and 200-row windows). The conventional 0.10 level lies inside the noise floor of this window size.
- DPD > 0.20: no false alert in 30 null runs; detection 7% at realized DPD 0.105, 47% at 0.177, 83% at 0.25, 100% at 0.40.
- DPD > 0.10: detection 77% to 100% across magnitudes, but 27% of null runs raise a false alert.
- Median detection delay: 99 to 249 rows after the onset (about two to five 50-row steps).
- Rule-breach test suite: 46 tests (drift, bias, null runs, recovery, repeatability), all passing.

## Limits
- One dataset (German Credit); the fraud model is not evaluated because its PSI behaviour is still unexplained (see update7-notes.md).
- Bootstrapping resamples 1,000 real rows with replacement, so the null runs are an idealised no-drift case with no real temporal structure. Windows overlap, so consecutive windows are not independent.
- Only mean shifts of a single numeric feature and outcome flips for one group were injected. KS, categorical PSI, simultaneous drifts and gradual drift were not evaluated.
- Precision pooled over magnitudes depends on the mix of magnitudes chosen; the per-magnitude rows are the primary result.
- Alerts are signals for human review, not conclusions.