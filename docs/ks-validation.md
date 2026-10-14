# KS test: hand-computed validation

The Kolmogorov-Smirnov (KS) two-sample test is Sentinel's second drift metric
(`ks_two_sample` in `backend/app/drift.py`, rolling version in
`backend/app/window_ks.py`).

## What it computes

D = the largest vertical gap between the two empirical CDFs (baseline and comparison).
D is 0 for identical samples and 1 when the samples do not overlap. No bins are needed.

p-value = P(a gap at least this large | both samples come from the same distribution),
from the asymptotic Kolmogorov distribution with Stephens' correction:

    lambda = (sqrt(ne) + 0.12 + 0.11 / sqrt(ne)) * D,   ne = n*m / (n+m)
    p = 2 * sum_{k>=1} (-1)^(k-1) * exp(-2 k^2 lambda^2)

Drift is flagged when p < 0.05 (`KS_ALPHA`). With very large windows a tiny D can
give a tiny p, so D is reported next to p and should be read together with it.

## Worked example 1 (no ties)

a = 1 2 3 4 5, b = 3 4 5 6 7, five values each, so each CDF step is 0.2.

| x  | F_a | F_b | gap |
|----|-----|-----|-----|
| 1  | 0.2 | 0.0 | 0.2 |
| 2  | 0.4 | 0.0 | 0.4 |
| 3  | 0.6 | 0.2 | 0.4 |
| 4  | 0.8 | 0.4 | 0.4 |
| 5  | 1.0 | 0.6 | 0.4 |
| 6  | 1.0 | 0.8 | 0.2 |
| 7  | 1.0 | 1.0 | 0.0 |

D = 0.4. Test: `test_hand_computed_example`.

## Worked example 2 (ties)

a = 1 2 2 3, b = 2 3 3 4, four values each, so each CDF step is 0.25.

| x | F_a  | F_b  | gap  |
|---|------|------|------|
| 1 | 0.25 | 0.00 | 0.25 |
| 2 | 0.75 | 0.25 | 0.50 |
| 3 | 1.00 | 0.75 | 0.25 |
| 4 | 1.00 | 1.00 | 0.00 |

D = 0.5. Both copies of a repeated value must be counted before the CDFs are
compared; stepping through the values one at a time would report a smaller D.
Test: `test_hand_computed_example_with_ties`.

## Edge cases covered by tests

Identical samples (D = 0, p = 1), non-overlapping samples (D = 1), a constant column
against the same or a different constant, missing values (left out and reported),
empty or tiny windows (`InsufficientData`), an outlier (moves D by at most its share
of the sample).

## Cross-check against SciPy

`python tools/check_ks_vs_scipy.py` compares D and p with `scipy.stats.ks_2samp` on
random samples. SciPy is used only as an independent reference. The p-value here is
an asymptotic approximation, so it differs slightly from SciPy's exact p-value for
small samples; the output of the run is recorded in Status Report 4.

## Rolling window

`RollingKs` keeps the window as an always-sorted list (`bisect.insort`, binary-search
removal), so no sorting is done per update. D is still a merge over both lists, O(baseline
+ window) per result, so this is cheaper per update than recomputing from raw values
but not constant-time like `RollingPsi`. `tests/test_ks.py` checks that the rolling
result equals `ks_two_sample` on the same window after every update.
