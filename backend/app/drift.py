"""Population Stability Index (PSI), the first drift metric in Sentinel.

PSI compares how a value is distributed in a baseline window (expected) with a
comparison window (actual). Both are split into the same bins:

    PSI = sum over bins of (actual% - expected%) * ln(actual% / expected%)

Rule of thumb: below 0.1 stable, 0.1 to 0.25 moderate shift, above 0.25 large shift.

Edge cases handled here:
  * empty bins / zero proportions: a proportion is never allowed below EPSILON,
    so ln(0) and division by zero cannot happen;
  * missing values (None / NaN): left out of the bins and reported as a fraction;
  * very small windows: fewer than MIN_WINDOW usable values raises InsufficientData
    instead of returning a number that means nothing;
  * constant baseline column: quantile bins cannot be built, so the baseline value
    gets its own bin and everything else counts as "other" (flagged in the result).

Pure Python (standard library only) on purpose.
"""
import math
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass

EPSILON = 1e-4
MIN_WINDOW = 30
DEFAULT_BINS = 10


class InsufficientData(ValueError):
    """A window has too few usable values to compute a meaningful PSI."""


@dataclass(frozen=True)
class PsiResult:
    """Outcome of a PSI calculation: the value, a status and the number of usable values on each side."""
    psi: float
    status: str  # "ok" or "constant_baseline"
    n_baseline: int  # usable (non-missing) values
    n_comparison: int
    missing_baseline: float  # fraction of values that were missing
    missing_comparison: float
    n_bins: int


def psi_from_proportions(expected, actual, epsilon=EPSILON):
    """PSI from two lists of bin proportions (each must sum to 1)."""
    if len(expected) != len(actual) or len(expected) == 0:
        raise ValueError("expected and actual must be non-empty and the same length")
    for name, props in (("expected", expected), ("actual", actual)):
        if any(p < 0 for p in props):
            raise ValueError(f"{name} contains a negative proportion")
        if abs(sum(props) - 1.0) > 1e-6:
            raise ValueError(f"{name} proportions must sum to 1, got {sum(props)}")
    total = 0.0
    for e, a in zip(expected, actual):
        e = max(e, epsilon)
        a = max(a, epsilon)
        total += (a - e) * math.log(a / e)
    return total


def interpret(psi):
    """Name the usual PSI band: below 0.1 stable, up to 0.25 moderate, above 0.25 significant."""
    if psi < 0.1:
        return "stable"
    if psi <= 0.25:
        return "moderate"
    return "significant"


def _is_missing(value):
    """True for None and NaN."""
    return value is None or (isinstance(value, float) and math.isnan(value))


def _clean(values, min_size):
    """Drop missing values; raise InsufficientData if fewer than min_size remain.

    Returns the remaining values and the fraction that was missing.
    """
    clean = [v for v in values if not _is_missing(v)]
    if len(clean) < min_size:
        raise InsufficientData(
            f"{len(clean)} usable values, need at least {min_size}"
        )
    return clean, 1 - len(clean) / len(values)


def _quantile(sorted_values, q):
    """Linearly interpolated quantile q (0 to 1) of an already sorted list."""
    pos = q * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _proportions(counts, n):
    """Turn bin counts into proportions of n."""
    return [c / n for c in counts]


def psi_numeric(baseline, comparison, bins=DEFAULT_BINS, min_size=MIN_WINDOW,
                epsilon=EPSILON):
    """PSI between a baseline sample and a comparison sample of numbers.

    Bins are built from the baseline; epsilon keeps empty bins from producing log(0).
    """
    base, miss_b = _clean(baseline, min_size)
    comp, miss_c = _clean(comparison, min_size)

    if min(base) == max(base):
        # Constant baseline: one bin for the baseline value, one for anything else.
        c = base[0]
        expected = [1.0, 0.0]
        equal = sum(1 for v in comp if v == c)
        actual = [equal / len(comp), 1 - equal / len(comp)]
        status, n_bins = "constant_baseline", 2
    else:
        ordered = sorted(base)
        edges = sorted({_quantile(ordered, i / bins) for i in range(1, bins)})
        n_bins = len(edges) + 1
        # Outer bins are open-ended, so comparison values outside the baseline
        # range still land in the first or last bin.
        expected = _proportions(
            _count_bins(base, edges, n_bins), len(base))
        actual = _proportions(
            _count_bins(comp, edges, n_bins), len(comp))
        status = "ok"

    return PsiResult(
        psi=psi_from_proportions(expected, actual, epsilon),
        status=status,
        n_baseline=len(base),
        n_comparison=len(comp),
        missing_baseline=miss_b,
        missing_comparison=miss_c,
        n_bins=n_bins,
    )


def _count_bins(values, edges, n_bins):
    """Count the values in each bin; the last bin is open-ended."""
    counts = [0] * n_bins
    for v in values:
        counts[bisect_left(edges, v)] += 1
    return counts


def psi_categorical(baseline, comparison, min_size=MIN_WINDOW, epsilon=EPSILON):
    """PSI between two samples of categories; each category seen in either sample gets its own bin."""
    base, miss_b = _clean(baseline, min_size)
    comp, miss_c = _clean(comparison, min_size)
    base_counts, comp_counts = Counter(base), Counter(comp)
    categories = sorted(set(base_counts) | set(comp_counts), key=str)
    expected = [base_counts[c] / len(base) for c in categories]
    actual = [comp_counts[c] / len(comp) for c in categories]
    return PsiResult(
        psi=psi_from_proportions(expected, actual, epsilon),
        status="ok",
        n_baseline=len(base),
        n_comparison=len(comp),
        missing_baseline=miss_b,
        missing_comparison=miss_c,
        n_bins=len(categories),
    )


# ---------------------------------------------------------------------------
# Kolmogorov-Smirnov two-sample test (the second drift metric)
#
# D = the largest vertical gap between the two empirical CDFs. It is 0 for identical
# samples and 1 when the samples do not overlap at all. Unlike PSI it needs no bins.
# The p-value answers "how likely is a gap this large if both samples came from the
# same distribution?" and is the asymptotic Kolmogorov distribution with Stephens'
# small-sample correction, which is accurate enough for windows of 30+ values.
# With very large windows even a tiny, harmless D gets a tiny p-value, so alerts
# should look at D as well as p.
# ---------------------------------------------------------------------------
KS_ALPHA = 0.05


@dataclass(frozen=True)
class KsResult:
    """Outcome of a two-sample KS test: the statistic D, its p-value and the number of usable values."""
    statistic: float  # D, between 0 and 1
    p_value: float
    n_baseline: int  # usable (non-missing) values
    n_comparison: int
    missing_baseline: float  # fraction of values that were missing
    missing_comparison: float


def ks_statistic_sorted(a, b):
    """D for two ascending lists. Ties are handled by stepping over every copy of a
    value before the CDFs are compared. Integer arithmetic until the final division,
    so the result is exact."""
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        raise ValueError("both samples must be non-empty")
    i = j = 0
    biggest = 0  # max |i*m - j*n|
    while i < n and j < m:
        x = a[i] if a[i] <= b[j] else b[j]
        while i < n and a[i] == x:
            i += 1
        while j < m and b[j] == x:
            j += 1
        biggest = max(biggest, abs(i * m - j * n))
    return biggest / (n * m)


def _kolmogorov_sf(lam):
    """P(K > lam) for the Kolmogorov distribution: 2 * sum (-1)^(k-1) exp(-2 k^2 lam^2)."""
    if lam <= 0:
        return 1.0
    total = 0.0
    for k in range(1, 101):
        term = (-1) ** (k - 1) * math.exp(-2.0 * k * k * lam * lam)
        total += term
        if abs(term) <= 1e-12 * abs(total):
            return min(1.0, max(0.0, 2.0 * total))
    return 1.0  # lam so small that the series does not converge: p is 1 for practical purposes


def ks_p_value(d, n, m):
    """Approximate p-value of the KS statistic d for samples of size n and m (Kolmogorov distribution)."""
    en = math.sqrt(n * m / (n + m))
    return _kolmogorov_sf((en + 0.12 + 0.11 / en) * d)


def ks_two_sample(baseline, comparison, min_size=MIN_WINDOW):
    """Two-sample Kolmogorov-Smirnov test between a baseline and a comparison sample."""
    base, miss_b = _clean(baseline, min_size)
    comp, miss_c = _clean(comparison, min_size)
    d = ks_statistic_sorted(sorted(base), sorted(comp))
    return KsResult(
        statistic=d,
        p_value=ks_p_value(d, len(base), len(comp)),
        n_baseline=len(base),
        n_comparison=len(comp),
        missing_baseline=miss_b,
        missing_comparison=miss_c,
    )


def ks_drift(result, alpha=KS_ALPHA):
    """True when the KS test rejects 'same distribution' at significance alpha."""
    return result.p_value < alpha
