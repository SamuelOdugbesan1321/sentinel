# PSI validation

## Definition

PSI = sum over bins of (actual% - expected%) * ln(actual% / expected%)

Expected = baseline window, actual = comparison window, both split into the same bins.
Rule of thumb: < 0.1 stable, 0.1 to 0.25 moderate, > 0.25 significant.

## Hand-computed reference example

Four bins. Baseline: 25% in each bin. Comparison: 10%, 20%, 30%, 40%.

| Bin | expected | actual | ln(actual / expected) | (actual - expected) * ln(...) |
|-----|----------|--------|-----------------------|-------------------------------|
| 1   | 0.25     | 0.10   | -0.916291             | (-0.15) * (-0.916291) = 0.137444 |
| 2   | 0.25     | 0.20   | -0.223144             | (-0.05) * (-0.223144) = 0.011157 |
| 3   | 0.25     | 0.30   |  0.182322             | ( 0.05) * ( 0.182322) = 0.009116 |
| 4   | 0.25     | 0.40   |  0.470004             | ( 0.15) * ( 0.470004) = 0.070501 |

PSI = 0.137444 + 0.011157 + 0.009116 + 0.070501 = 0.228217, i.e. about 0.2282
(moderate shift, just under the 0.25 "significant" line).

The unit test `test_hand_computed_reference_example` in backend/tests/test_drift.py
asserts that `psi_from_proportions` returns 0.2282 (tolerance 0.00005) for these inputs.

## Edge cases and how they are handled

| Case | Handling | Test |
|------|----------|------|
| Empty bin in one window | proportion floored at 1e-4, so ln(0) cannot occur; PSI stays finite and positive | test_empty_bin_in_actual/expected_gives_finite_positive_psi |
| Bin empty in both windows | contributes 0 | test_bin_empty_in_both_adds_nothing |
| Missing values (None / NaN) | excluded from the bins, missing fraction reported | test_numeric_missing_values_are_excluded_and_reported |
| Very small window | fewer than 30 usable values raises InsufficientData | test_small_window_is_refused |
| Window that is all missing | InsufficientData | test_window_that_is_all_missing_is_refused |
| Constant baseline column | baseline value gets its own bin, flagged constant_baseline; PSI 0 if unchanged, large if it changes | test_constant_baseline_* |
| Values outside the baseline range | outer bins are open-ended, so they are counted | test_numeric_comparison_outside_baseline_range_is_still_counted |
| New category in comparison window | gets its own bin, expected floored at 1e-4 | test_categorical_new_category_in_comparison_is_finite |
| Identical windows | PSI is exactly 0 | test_identical_distributions_give_zero |
| Invalid proportions | rejected (negative, wrong length, not summing to 1) | test_invalid_proportions_are_rejected |

## Design choices and limits

* Numeric columns use 10 quantile bins taken from the baseline window (fewer when
  the baseline has many tied values).
* The floor of 1e-4 and the minimum window of 30 are defaults, passed as parameters.
* PSI is symmetric only when no bin is empty, because of the floor.
* On the stored German Credit data there is no real drift over time, so the real
  split is expected to be stable. The shifted comparison in tools/run_psi.py is a
  simulation used only to show that a change is detected.
