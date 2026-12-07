"""Rolling-window drift engine: PSI that updates one record at a time.

The batch function psi_numeric() takes a whole comparison list and re-bins all of
it on every call, so keeping a live drift number over a growing history costs
O(history) per update. Here the baseline is binned once and the comparison window
is kept as a running count per bin:

    add(value)   -> one bin count goes up by 1; if the window is full, the oldest
                    record leaves and its bin count goes down by 1
    result()     -> PSI from the bin counts (a fixed number of bins, independent
                    of how many records have been seen)

The window is count-based: it holds the most recent `window_size` records. Records
with a missing value (None / NaN) occupy a slot but are left out of the bins, the
same way psi_numeric leaves them out, so result() always equals
psi_numeric(baseline, current_window) exactly. tests/test_window.py checks this
after every single update.

Numeric features only. Pure Python (standard library only).
"""
from bisect import bisect_left
from collections import deque

from .drift import (
    DEFAULT_BINS,
    EPSILON,
    MIN_WINDOW,
    InsufficientData,
    PsiResult,
    _clean,
    _count_bins,
    _is_missing,
    _proportions,
    _quantile,
    psi_from_proportions,
)


class RollingPsi:
    """PSI of the last `window_size` values against a fixed baseline."""

    def __init__(self, baseline, window_size, bins=DEFAULT_BINS,
                 min_size=MIN_WINDOW, epsilon=EPSILON):
        """Set up the baseline bin counts; window_size must be at least min_size."""
        if window_size < min_size:
            raise ValueError(
                f"window_size ({window_size}) must be at least min_size ({min_size})"
            )
        base, miss_b = _clean(baseline, min_size)
        self._window_size = window_size
        self._min_size = min_size
        self._epsilon = epsilon
        self._n_baseline = len(base)
        self._missing_baseline = miss_b

        if min(base) == max(base):
            # Constant baseline: bin 0 = "equal to the baseline value", bin 1 = other.
            self._constant = base[0]
            self._edges = None
            self._n_bins = 2
            self._expected = [1.0, 0.0]
            self._status = "constant_baseline"
        else:
            ordered = sorted(base)
            self._constant = None
            self._edges = sorted({_quantile(ordered, i / bins) for i in range(1, bins)})
            self._n_bins = len(self._edges) + 1
            self._expected = _proportions(
                _count_bins(base, self._edges, self._n_bins), len(base)
            )
            self._status = "ok"

        self._counts = [0] * self._n_bins
        self._usable = 0  # records in the window that have a value
        self._window = deque()  # (value, bin index or None), oldest first

    def _bin_of(self, value):
        """Index of the bin a value falls in, using the same rule as drift._count_bins."""
        if self._edges is None:
            return 0 if value == self._constant else 1
        # same rule as drift._count_bins; outer bins are open-ended
        return bisect_left(self._edges, value)

    def add(self, value):
        """Add the newest record's value; drop the oldest if the window is full."""
        index = None if _is_missing(value) else self._bin_of(value)
        self._window.append((value, index))
        if index is not None:
            self._counts[index] += 1
            self._usable += 1
        if len(self._window) > self._window_size:
            _, old_index = self._window.popleft()
            if old_index is not None:
                self._counts[old_index] -= 1
                self._usable -= 1

    def add_many(self, values):
        """Add values one by one, in order."""
        for value in values:
            self.add(value)

    def __len__(self):
        """Number of values currently in the window."""
        return len(self._window)

    @property
    def usable(self):
        """Number of records in the window that have a value."""
        return self._usable

    def values(self):
        """The raw values currently in the window, oldest first."""
        return [value for value, _ in self._window]

    def result(self):
        """PSI of the current window. Raises InsufficientData while the window has
        fewer than min_size usable values."""
        if self._usable < self._min_size:
            raise InsufficientData(
                f"{self._usable} usable values in the window, need at least "
                f"{self._min_size}"
            )
        total = len(self._window)
        return PsiResult(
            psi=psi_from_proportions(
                self._expected, _proportions(self._counts, self._usable),
                self._epsilon,
            ),
            status=self._status,
            n_baseline=self._n_baseline,
            n_comparison=self._usable,
            missing_baseline=self._missing_baseline,
            missing_comparison=1 - self._usable / total,
            n_bins=self._n_bins,
        )


class RollingFeatureMonitor:
    """One RollingPsi per numeric feature, fed with whole decision records.

    baseline_rows: list of feature dicts (the reference period).
    features:      names of the numeric features to monitor.
    """

    def __init__(self, baseline_rows, features, window_size, **kwargs):
        """Create one RollingPsi per feature, each built from the baseline rows."""
        self._features = list(features)
        self._psi = {
            name: RollingPsi([row.get(name) for row in baseline_rows], window_size,
                             **kwargs)
            for name in self._features
        }

    def add_record(self, features):
        """Add one decision's features dict; a feature that is absent counts as
        missing."""
        for name, tracker in self._psi.items():
            tracker.add(features.get(name))

    def results(self):
        """{feature: PsiResult}, or {feature: None} while its window is too small."""
        out = {}
        for name, tracker in self._psi.items():
            try:
                out[name] = tracker.result()
            except InsufficientData:
                out[name] = None
        return out
