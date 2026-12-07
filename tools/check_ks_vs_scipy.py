"""Cross-check Sentinel's KS test against SciPy on random data.

SciPy is only used here, as an independent reference; the platform itself does not
depend on it (it comes with scikit-learn from requirements-dev.txt).

Two sets of random samples (30 to 300 values each, shifts of 0 to 0.6 standard
deviations):
  * with ties (values rounded to 1 decimal): compares the statistic D
  * tie-free: compares D and the p-value (SciPy's exact p-value for small samples)
"""
import argparse
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.drift import ks_drift, ks_two_sample  # noqa: E402


def main():
    """Command-line entry point: compare Sentinel's KS test with SciPy on random samples."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cases", type=int, default=500)
    ap.add_argument("--seed", type=int, default=3)
    args = ap.parse_args()
    from scipy import stats

    rng = random.Random(args.seed)

    def sample(n, shift, decimals):
        """Draw n normal values shifted by `shift`, rounded to `decimals` places when given (creates ties)."""
        return [round(rng.gauss(shift, 1), decimals) if decimals is not None
                else rng.gauss(shift, 1) for _ in range(n)]

    worst_d_ties = 0.0
    for _ in range(args.cases):
        n, m = rng.randint(30, 300), rng.randint(30, 300)
        a, b = sample(n, 0, 1), sample(m, rng.choice([0, 0.2, 0.6]), 1)
        worst_d_ties = max(worst_d_ties,
                           abs(ks_two_sample(a, b).statistic - stats.ks_2samp(a, b).statistic))

    worst_d, p_diffs, flips = 0.0, [], 0
    for _ in range(args.cases):
        n, m = rng.randint(30, 300), rng.randint(30, 300)
        a, b = sample(n, 0, None), sample(m, rng.choice([0, 0.1, 0.3, 0.6]), None)
        ours, ref = ks_two_sample(a, b), stats.ks_2samp(a, b)
        worst_d = max(worst_d, abs(ours.statistic - ref.statistic))
        p_diffs.append(abs(ours.p_value - ref.pvalue))
        flips += ks_drift(ours) != (ref.pvalue < 0.05)

    print(f"cases per set: {args.cases} (window sizes 30-300, seed {args.seed})")
    print(f"statistic D, with ties:  largest difference from SciPy = {worst_d_ties:.2e}")
    print(f"statistic D, tie-free:   largest difference from SciPy = {worst_d:.2e}")
    print(f"p-value, tie-free:       median difference = {statistics.median(p_diffs):.4f}, "
          f"largest = {max(p_diffs):.4f}")
    print(f"drift decision at 5%:    differs from SciPy in {flips} of {args.cases} cases")


if __name__ == "__main__":
    main()
