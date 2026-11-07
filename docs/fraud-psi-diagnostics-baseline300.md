# Fraud PSI diagnostic (fraud_creditcard_v1)

Run on 2026-11-08 with tools/fraud_psi_diagnostic.py (read-only, same PSI code as the dashboard). Baseline = first 300 rows by time, windows = 500 rows, threshold 0.25.

## Setup
- rows: 10000, numeric features: 29
- baseline period: 2025-01-01 00:00 to 2025-01-01 03:21 UTC
- rest period: 2025-01-01 03:23 to 2025-01-02 23:59 UTC
- clock hours (UTC) that hold at least 1% of the baseline rows: [0, 1, 2, 3]
- true labels in baseline: {0: 268, 1: 32}; in the rest: {0: 9240, 1: 460}

## Baseline against everything after it
- 8 of 29 features >= 0.25, median PSI 0.130

## Window by window (as on the dashboard, non-overlapping)
| window end (UTC) | rows in baseline hours | fraud share | features >= 0.25 | same, label 0 only |
|---|---|---|---|---|
| 01-01 08:52 | 5% | 10.8% | 0 | 0 |
| 01-01 10:42 | 0% | 3.4% | 8 | 7 |
| 01-01 12:19 | 0% | 9.0% | 6 | 7 |
| 01-01 14:15 | 0% | 4.2% | 6 | 7 |
| 01-01 16:04 | 0% | 4.4% | 8 | 7 |
| 01-01 17:54 | 0% | 4.8% | 6 | 5 |
| 01-01 19:28 | 0% | 3.8% | 6 | 6 |
| 01-01 21:12 | 0% | 3.0% | 7 | 6 |
| 01-01 22:50 | 0% | 2.8% | 7 | 6 |
| 01-02 02:04 | 47% | 9.6% | 5 | 7 |
| 01-02 08:15 | 28% | 9.4% | 9 | 14 |
| 01-02 10:26 | 0% | 1.2% | 15 | 15 |
| 01-02 12:10 | 0% | 3.4% | 14 | 14 |
| 01-02 14:01 | 0% | 2.4% | 16 | 15 |
| 01-02 15:41 | 0% | 3.4% | 17 | 15 |
| 01-02 17:21 | 0% | 4.0% | 18 | 16 |
| 01-02 18:58 | 0% | 5.6% | 13 | 13 |
| 01-02 20:47 | 0% | 4.4% | 14 | 15 |
| 01-02 22:51 | 0% | 1.4% | 15 | 15 |

## Clock-matched comparison
- rest rows in the baseline's clock hours (397 rows): 7 of 29 features >= 0.25, median PSI 0.191
- rest rows in other clock hours (9303 rows): 8 of 29 features >= 0.25, median PSI 0.134

## Controls
- inside the baseline, first half against second half: 21 of 29 features >= 0.25, median PSI 0.471
- random 300 rows against another random 500 rows from the whole period (seed 7): 0 of 29 features >= 0.25, median PSI 0.042

## Per feature (PSI)
| feature | whole rest | baseline hours | other hours | random control |
|---|---|---|---|---|
| V12 | 0.984 | 0.054 | 1.169 | 0.041 |
| V14 | 0.663 | 0.191 | 0.751 | 0.020 |
| V13 | 0.516 | 0.043 | 0.617 | 0.019 |
| V11 | 0.491 | 0.166 | 0.523 | 0.018 |
| V3 | 0.468 | 0.924 | 0.456 | 0.056 |
| V9 | 0.302 | 0.121 | 0.341 | 0.039 |
| V22 | 0.276 | 0.631 | 0.266 | 0.030 |
| V1 | 0.271 | 0.884 | 0.263 | 0.014 |
| V28 | 0.187 | 0.721 | 0.180 | 0.042 |
| V2 | 0.181 | 0.109 | 0.196 | 0.041 |
| V26 | 0.180 | 0.217 | 0.183 | 0.032 |
| V17 | 0.154 | 0.101 | 0.166 | 0.122 |
| V21 | 0.146 | 0.229 | 0.148 | 0.032 |
| V20 | 0.136 | 0.238 | 0.134 | 0.154 |
| Amount | 0.130 | 0.092 | 0.135 | 0.042 |
| V25 | 0.122 | 0.339 | 0.116 | 0.005 |
| V10 | 0.121 | 0.055 | 0.133 | 0.049 |
| V4 | 0.119 | 0.245 | 0.125 | 0.041 |
| V23 | 0.084 | 0.264 | 0.079 | 0.072 |
| V27 | 0.076 | 0.069 | 0.082 | 0.077 |
| V15 | 0.073 | 0.632 | 0.081 | 0.056 |
| V6 | 0.062 | 0.133 | 0.064 | 0.044 |
| V24 | 0.056 | 0.162 | 0.053 | 0.058 |
| V5 | 0.048 | 0.241 | 0.046 | 0.029 |
| V7 | 0.042 | 0.244 | 0.040 | 0.071 |
| V8 | 0.037 | 0.242 | 0.035 | 0.028 |
| V16 | 0.036 | 0.109 | 0.039 | 0.062 |
| V18 | 0.034 | 0.140 | 0.033 | 0.058 |
| V19 | 0.021 | 0.089 | 0.020 | 0.080 |

How to read this: if the random control is near zero while the whole-rest and other-hours numbers are high, the PSI follows the clock time of the baseline rows. It does not show that the model or the data pipeline is faulty.
