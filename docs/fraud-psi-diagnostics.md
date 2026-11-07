# Fraud PSI diagnostic (fraud_creditcard_v1)

Run on 2026-11-08 with tools/fraud_psi_diagnostic.py (read-only, same PSI code as the dashboard). Baseline = first 2000 rows by time, windows = 500 rows, threshold 0.25.

## Setup
- rows: 10000, numeric features: 29
- baseline period: 2025-01-01 00:00 to 2025-01-01 13:02 UTC
- rest period: 2025-01-01 13:02 to 2025-01-02 23:59 UTC
- clock hours (UTC) that hold at least 1% of the baseline rows: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
- true labels in baseline: {0: 1844, 1: 156}; in the rest: {0: 7664, 1: 336}

## Baseline against everything after it
- 3 of 29 features >= 0.25, median PSI 0.060

## Window by window (as on the dashboard, non-overlapping)
| window end (UTC) | rows in baseline hours | fraud share | features >= 0.25 | same, label 0 only |
|---|---|---|---|---|
| 01-01 15:00 | 0% | 4.2% | 1 | 1 |
| 01-01 16:45 | 0% | 5.2% | 1 | 1 |
| 01-01 18:30 | 0% | 3.8% | 1 | 1 |
| 01-01 20:15 | 0% | 3.8% | 2 | 2 |
| 01-01 21:52 | 0% | 4.0% | 1 | 1 |
| 01-01 23:37 | 0% | 2.0% | 1 | 1 |
| 01-02 05:07 | 87% | 15.8% | 13 | 12 |
| 01-02 09:17 | 100% | 2.0% | 10 | 10 |
| 01-02 11:11 | 100% | 1.6% | 9 | 10 |
| 01-02 12:53 | 100% | 3.2% | 9 | 11 |
| 01-02 14:36 | 6% | 2.4% | 9 | 9 |
| 01-02 16:20 | 0% | 4.2% | 11 | 14 |
| 01-02 18:01 | 0% | 4.6% | 11 | 9 |
| 01-02 19:36 | 0% | 5.6% | 10 | 11 |
| 01-02 21:32 | 0% | 2.6% | 10 | 12 |
| 01-02 23:59 | 0% | 2.2% | 12 | 13 |

## Clock-matched comparison
- rest rows in the baseline's clock hours (1966 rows): 7 of 29 features >= 0.25, median PSI 0.133
- rest rows in other clock hours (6034 rows): 3 of 29 features >= 0.25, median PSI 0.049

## Controls
- inside the baseline, first half against second half: 4 of 29 features >= 0.25, median PSI 0.038
- random 2000 rows against another random 500 rows from the whole period (seed 7): 0 of 29 features >= 0.25, median PSI 0.020

## Per feature (PSI)
| feature | whole rest | baseline hours | other hours | random control |
|---|---|---|---|---|
| V3 | 0.440 | 1.076 | 0.304 | 0.015 |
| V1 | 0.403 | 1.380 | 0.268 | 0.016 |
| V28 | 0.303 | 0.923 | 0.197 | 0.021 |
| V11 | 0.216 | 0.219 | 0.223 | 0.015 |
| V25 | 0.214 | 0.438 | 0.158 | 0.049 |
| V12 | 0.154 | 0.017 | 0.402 | 0.040 |
| V22 | 0.135 | 0.337 | 0.090 | 0.030 |
| V5 | 0.124 | 0.334 | 0.079 | 0.008 |
| V4 | 0.102 | 0.183 | 0.089 | 0.018 |
| V23 | 0.100 | 0.204 | 0.078 | 0.016 |
| V26 | 0.077 | 0.180 | 0.058 | 0.035 |
| V15 | 0.075 | 0.322 | 0.044 | 0.007 |
| V7 | 0.070 | 0.172 | 0.049 | 0.033 |
| V13 | 0.069 | 0.013 | 0.170 | 0.029 |
| V21 | 0.060 | 0.133 | 0.048 | 0.032 |
| V8 | 0.056 | 0.189 | 0.033 | 0.039 |
| V20 | 0.054 | 0.105 | 0.044 | 0.016 |
| V18 | 0.050 | 0.095 | 0.042 | 0.020 |
| V24 | 0.048 | 0.141 | 0.033 | 0.026 |
| V14 | 0.045 | 0.069 | 0.121 | 0.022 |
| V17 | 0.041 | 0.041 | 0.049 | 0.019 |
| V6 | 0.040 | 0.059 | 0.039 | 0.016 |
| V10 | 0.033 | 0.043 | 0.034 | 0.021 |
| V19 | 0.029 | 0.025 | 0.033 | 0.011 |
| V9 | 0.022 | 0.077 | 0.051 | 0.006 |
| V27 | 0.020 | 0.069 | 0.014 | 0.026 |
| V16 | 0.016 | 0.014 | 0.022 | 0.021 |
| Amount | 0.015 | 0.014 | 0.016 | 0.017 |
| V2 | 0.012 | 0.028 | 0.011 | 0.018 |

How to read this: if the random control is near zero while the whole-rest and other-hours numbers are high, the PSI follows the clock time of the baseline rows. It does not show that the model or the data pipeline is faulty.
