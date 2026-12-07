"""Rolling-window KS test: the second drift metric over a sliding window.

PSI can be kept as a few bin counts (see window.py). KS needs the actual values, so
the window is kept as an always-sorted list:

    add(value)   -> bisect.insort puts the new value in its place (binary search for
                    the position, no re-sorting); the oldest value is removed by
                    binary search too
    result()     -> D from one merge pass over the two sorted lists, p-value from D

The baseline is sorted once, when the object is created. What is saved compared with
ks_two_sample() on the raw window is the sorting and the list building on every
update; the merge itself is still O(baseline + window) per result(), so this is
cheaper per update but not constant-time like RollingPsi.

Same window rules as RollingPsi: count-based, missing values (None / NaN) occupy a
slot but are left out of the test, and result() always equals
ks_two_sample(baseline, current_window).
"""
from bisect import bisect_left, insort
from collections import deque

from .drift import (
    MIN_WINDOW,
    InsufficientData,
    KsResult,
    _clean,
    _is_missing,
    ks_p_value,
    ks_statistic_sorted,
)


class RollingKs:
    """KS test of the last `window_size` values against a fixed baseline."""

    def __init__(self, baseline, window_size, min_size=MIN_WINDOW):
        """Store the sorted baseline; window_size must be at least min_size."""
        if window_size < min_size:
            raise ValueError(
                f"window_size ({window_size}) must be at least min_size ({min_size})"
            )
        base, miss_b = _clean(baseline, min_size)
        self._baseline = sorted(base)
        self._missing_baseline = miss_b
        self._window_size = window_size
        self._min_size = min_size
        self._window = deque()  # raw values in arrival order (including missing)
        self._sorted = []  # usable values of the window, ascending

    def add(self, value):
        """Add the newest record's value; drop the oldest if the window is full."""
        self._window.append(value)
        if not _is_missing(value):
            insort(self._sorted, value)
        if len(self._window) > self._window_size:
            old = self._window.popleft()
            if not _is_missing(old):
                del self._sorted[bisect_left(self._sorted, old)]

    def add_many(self, values):
        """Add values one by one, in order."""
        for value in values:
            self.add(value)

    def __len__(self):
        """Number of values currently in the window."""
        return len(self._window)

    @property
    def usable(self):
        """Number of usable (non-missing) values in the window."""
        return len(self._sorted)

    def values(self):
        """The raw values currently in the window, oldest first."""
        return list(self._window)

    def result(self):
        """KS result for the current window. Raises InsufficientData while the window
        has fewer than min_size usable values."""
        if len(self._sorted) < self._min_size:
            raise InsufficientData(
                f"{len(self._sorted)} usable values in the window, need at least "
                f"{self._min_size}"
            )
        d = ks_statistic_sorted(self._baseline, self._sorted)
        return KsResult(
            statistic=d,
            p_value=ks_p_value(d, len(self._baseline), len(self._sorted)),
            n_baseline=len(self._baseline),
            n_comparison=len(self._sorted),
            missing_baseline=self._missing_baseline,
            missing_comparison=1 - len(self._sorted) / len(self._window),
        )
