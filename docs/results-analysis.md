# Update 9: analysis of the evaluation results

This section analyses the results of the Update 8 injection experiment
(docs/evaluation/results.md) and the Update 9 window-size sensitivity run
(docs/evaluation/sensitivity/results.md). The verdicts on the success criteria are in
docs/evaluation/success-criteria.md and docs/requirements.md (R-1 to R-4). Every number
below is taken from those files.

## 1. Set-up

| Item | Update 8 experiment | Update 9 sensitivity |
|---|---|---|
| Data | 1,000 real German Credit rows, resampled (bootstrap) per seed | same |
| Window size | 200 rows | 100, 200 and 400 rows |
| Baseline, step | 300 rows, 50 rows | 300 rows, 50 rows |
| Injection onset | row 600 | row 1100 of 1,600 rows per trial |
| Seeds per condition | 30 | 100 |
| Injected drift | mean shift of a feature, in SD (0.25 to 2.0) | 0.5 SD |
| Injected bias | outcome flips for the group sex = F (0.1 to 0.5) | flip share 0.3 |
| Null runs | magnitude 0, nothing injected | same |

Intervals are 95% Wilson intervals. A detection is an alert from a window that contains
at least one injected row; any earlier alert is a false alert.

## 2. Finding 1: the noise floor decides which threshold is usable

Without any injection the metrics are not zero. Peak value after the injection point in
the null runs:

| metric | statistic | window 100 | window 200 | window 400 |
|---|---|---|---|---|
| PSI age | mean | 0.233 | 0.127 | 0.075 |
| PSI age | 95th percentile | 0.350 | 0.217 | 0.120 |
| PSI age | maximum | 0.669 | 0.263 | 0.145 |
| PSI credit_amount | mean | 0.242 | 0.121 | 0.073 |
| PSI credit_amount | 95th percentile | 0.367 | 0.188 | 0.120 |
| PSI credit_amount | maximum | 0.846 | 0.259 | 0.145 |
| DPD sex | mean | 0.167 | 0.131 | 0.097 |
| DPD sex | 95th percentile | 0.273 | 0.207 | 0.150 |
| DPD sex | maximum | 0.371 | 0.233 | 0.192 |

The PSI noise roughly halves when the window doubles; the DPD noise falls more slowly.
The conventional PSI level of 0.10 lies below the mean noise peak at windows of 100 and
200 rows, and below the 95th percentile even at 400 rows. The PSI level 0.25 lies above
the 95th percentile at 200 rows and above, but not at 100 rows (maximum 0.669 and 0.846).

## 3. Finding 2: false alerts follow the noise floor

Null runs with at least one false alert, 100 runs each (1,600 rows, 19 to 25 windows per
run, so every run offers many chances for a false alert):

| rule | window 100 | window 200 | window 400 |
|---|---|---|---|
| DPD of sex > 0.1, 3 windows | 46% | 56% | 32% |
| DPD of sex > 0.2, 3 windows | 1% | 0% | 0% |
| PSI of age > 0.1, 2 windows | 100% | 75% | 15% |
| PSI of age > 0.25, 2 windows | 14% | 0% | 0% |
| PSI of credit_amount > 0.1, 2 windows | 100% | 78% | 11% |
| PSI of credit_amount > 0.25, 2 windows | 14% | 0% | 0% |

In the shorter Update 8 runs (window 200, fewer windows per run) the same rules gave 50%
(PSI > 0.1) and 27% (DPD > 0.1) of null runs with a false alert and 0% for PSI > 0.25 and
DPD > 0.2. The rate per run therefore depends on the number of windows in the run, and
reported rates must always state it.

## 4. Finding 3: detection delay is the price of a quiet threshold

New alert after the onset (in brackets: including runs already alerting), median delay in
rows, drift of 0.5 SD and bias flip share 0.3:

| rule | window 100 | window 200 | window 400 |
|---|---|---|---|
| DPD of sex > 0.1, 3 windows | 92% (97%), 249 | 92% (100%), 149 | 94% (100%), 249 |
| DPD of sex > 0.2, 3 windows | 67% (67%), 299 | 90% (90%), 249 | 84% (84%), 374 |
| PSI of age > 0.1, 2 windows | 58% (100%), 99 | 90% (100%), 149 | 98% (100%), 199 |
| PSI of age > 0.25, 2 windows | 100% (100%), 149 | 100% (100%), 199 | 100% (100%), 324 |
| PSI of credit_amount > 0.1, 2 windows | 58% (100%), 99 | 87% (100%), 99 | 99% (100%), 149 |
| PSI of credit_amount > 0.25, 2 windows | 100% (100%), 99 | 100% (100%), 149 | 100% (100%), 249 |

For the rule PSI > 0.25 the median delay grows from 149 to 324 rows (age) and from 99 to
249 rows (credit_amount) as the window grows from 100 to 400 rows. A larger window gives
fewer false alerts and a slower alarm; neither is free.

## 5. Finding 4: one alert per episode hides later detections

Sentinel raises one alert per breach episode. A false alert that starts before the
injection and keeps breaching into it hides the real detection. In the Update 8 run for
PSI of age > 0.1 (window 200) the number of masked runs rose from 5 to 10 of 30 as the
shift grew from 0.25 to 2.0 SD, while the share of runs with a new alert after the onset
fell from 83% to 67%; counting masked runs as already alerting, detection was 100% at
every magnitude. Scoring that ignores masking would report that stronger shifts are
detected less often, which is an artefact of the alert policy and not of the metric.

## 6. Finding 5: success criteria

| Criterion | Result |
|---|---|
| SC-1 (drift of at least 0.5 SD, recall of at least 90% within 2 windows, at most 5% false-positive runs over at least 30 no-drift runs) | Met for PSI > 0.25 at windows of 200 and 400 rows, both features, 100 no-drift runs, 0 false-alert runs (CI 0% to 4%), recall 100% at 0.5, 1 and 2 SD. Not met for PSI > 0.10 at any window and not for PSI > 0.25 at window 100. |
| SC-2 (disparity of at least 0.10, recall of at least 90%, at most 5% false-positive runs) | Not met at 0.10 in any configuration. Both limits are met from a realized DPD of about 0.27 at window 200 (rule DPD > 0.20), and about 0.42 at windows 100 and 400. |
| SC-3 (policy engine, all rule breaches alert) | Rule-breach suite of 46 tests passes (suite total 244 at Update 8). |

## 7. Defects found and what was done

| Finding | Status |
|---|---|
| The conventional PSI level 0.10 and a DPD level of 0.10 produce false alerts at small windows | Documented as watch levels; thresholds tied to a minimum window (docs/requirements.md R-1, R-2, R-4) |
| Evaluation scoring counted masked runs as misses | Fixed in Update 8; both counts are reported |
| docs/rule-syntax.md omitted the required rationale field | Fixed in Update 9 |
| Earlier status reports named the PSI window requirement FR-10; in Report 1, FR-10 is equalized odds | Corrected in docs/requirements.md; PSI and window requirements are FR-06, FR-08 and SC-1 |
| A statement that noise falls as one over the window size held for PSI but not for DPD | Corrected in the data-scientist guide |
| The dashboard shows no warning for small windows | Not implemented; manual guidance in docs/user-guide-data-scientist.md |
| The cause of the PSI jump in the fraud model is unexplained | Open (docs/fraud-psi-diagnostics.md) |

## 8. Limits of these results

- One model and one data set (German Credit, 1,000 rows). Trials resample the same rows,
  so seeds are not independent samples of a population.
- Fraud is not formally evaluated.
- DPD of age_group is undefined in 41% of random 200-row windows (122 of 300, docs/fairlearn-validation.md) because one group has fewer than 30 rows, so fairness on small groups needs larger windows.
- The number of bins (10) was not varied; the baseline size was varied at one window size only (section 10).
- With a step of 50 rows consecutive windows overlap strongly, so persistence of two or
  three windows is weaker evidence than two or three independent windows.
- Injected shifts are synthetic: a mean shift of one feature and flips of outcomes for one
  group. Real drift can differ in form.
- "Within 2 windows" is read as 2 x window size in rows; another reading changes the
  recall figures.

## 9. What this means

1. Fixed conventional thresholds are not portable across window sizes; a threshold must
   be reported together with the window size and the noise floor at that size.
2. A quiet rule (PSI > 0.25, window of 200 rows or more) met SC-1; a sensitive rule
   (PSI > 0.10) did not meet its false-positive limit at any tested window size (11% to 15% of null runs had a false alert at 400 rows).
3. A disparity of 0.10 cannot be detected with 5% or fewer false-alert runs at the tested
   window sizes; the smallest disparity detected under both limits was about 0.27.

## 10. Update 10 addition: baseline size

The experiment was repeated with baselines of 100, 200, 300 and 500 rows at a fixed window
of 200 rows (docs/evaluation/baseline/results.md, 100 seeds, 1,600 rows per trial, step 50).
The run with a baseline of 300 rows reproduces the window-200 column of the window-size run
exactly, so the experiment is deterministic.

| rule (null runs with a false alert) | baseline 100 | baseline 200 | baseline 300 | baseline 500 |
|---|---|---|---|---|
| PSI of age > 0.10, 2 windows | 97% | 80% | 75% | 46% |
| PSI of age > 0.25, 2 windows | 22% | 1% | 0% | 0% |
| PSI of credit_amount > 0.10, 2 windows | 94% | 89% | 78% | 46% |
| PSI of credit_amount > 0.25, 2 windows | 18% | 0% | 0% | 0% |
| DPD of sex > 0.10, 3 windows | 62% | 59% | 56% | 52% |
| DPD of sex > 0.20, 3 windows | 0% | 0% | 0% | 0% |

| metric | mean noise peak | baseline 100 | baseline 200 | baseline 300 | baseline 500 |
|---|---|---|---|---|---|
| PSI age | mean | 0.200 | 0.139 | 0.127 | 0.110 |
| PSI credit_amount | mean | 0.190 | 0.140 | 0.121 | 0.103 |
| DPD sex | mean | 0.131 | 0.131 | 0.131 | 0.131 |

Findings:

1. **The baseline is a second source of PSI noise.** The PSI compares two samples, and the
   estimate from the baseline sample is noisy when the baseline is short. The DPD has no
   baseline, so its noise does not change.
2. **PSI 0.25 needs a baseline of at least 200 rows at window 200.** SC-1 is met for PSI >
   0.25 with a baseline of 200, 300 and 500 rows and not met with 100 rows (22% and 18% of
   null runs with a false alert).
3. **A larger baseline does not rescue PSI 0.10.** At a baseline of 500 rows 46% of null runs
   still raised a false alert. A baseline of 300 rows with a window of 400 rows and a baseline
   of 500 rows with a window of 200 rows both give 19 windows per run; the first gives 15%
   and 11% of null runs with a false alert, the second 46% and 46%. In the tested range the
   window is the stronger lever.
4. **The DPD false-alert rate fell from 62% to 52% although its noise did not change.** A
   larger baseline leaves fewer windows in a stream of fixed length (27, 25, 23 and 19), so
   there are fewer chances for a false alert. The rate per run depends on the number of
   windows, as in section 3.
5. **Detection delay does not depend on the baseline** (149 to 199 rows for PSI > 0.25).
   Detection that counts only new alerts rises with the baseline for PSI > 0.10 (44% to 97%)
   because fewer earlier false alerts hide the real detection (finding 4 of section 5).

Limit: the baseline was varied at one window size and with one data set.
