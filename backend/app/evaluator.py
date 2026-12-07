"""Policy-rule evaluation (Status Update 6, recovery added in Update 7).

Pure functions: no database and no web imports, so they can be tested
against hand-computed series. The database side lives in alerting.py.

A window breaches a rule when  value <comparator> threshold  is true.
An alert is raised when the breach has lasted `persistence` consecutive
windows. A longer breach raises that one alert only. The first window that
does not breach after such an episode is its recovery, and a later breach
starts a new episode (and a new alert). A breach that never reaches
`persistence` windows is not an episode and has no alert and no recovery.
"""
from dataclasses import dataclass
from typing import Optional

from .rules import Comparator

_SYMBOL = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


def _plain(x):
    """Enum member or plain string -> plain string."""
    return getattr(x, "value", x)


def is_breach(value: float, comparator, threshold: float) -> bool:
    """True if value breaches the threshold under the comparator (gt, gte, lt or lte)."""
    c = Comparator(_plain(comparator))
    if c is Comparator.gt:
        return value > threshold
    if c is Comparator.gte:
        return value >= threshold
    if c is Comparator.lt:
        return value < threshold
    return value <= threshold


@dataclass(frozen=True)
class AlertCandidate:
    """A breach long enough to raise an alert: its snapshot, window end, value and run length."""
    snapshot_id: object
    window_end: object
    value: float
    run_length: int


@dataclass(frozen=True)
class Episode:
    """One alerting breach and, once it has ended, the first window after it
    that did not breach (a dict with snapshot_id, window_end, value)."""
    alert: AlertCandidate
    recovery: Optional[dict] = None


def find_episodes(points, comparator, threshold: float, persistence: int) -> list[Episode]:
    """points: dicts with snapshot_id, window_end, value; oldest first."""
    if persistence < 1:
        raise ValueError("persistence must be at least 1")
    episodes = []
    run = 0
    open_index = None
    for p in points:
        if is_breach(p["value"], comparator, threshold):
            run += 1
            if run == persistence:
                episodes.append(
                    Episode(AlertCandidate(p["snapshot_id"], p["window_end"], p["value"], run))
                )
                open_index = len(episodes) - 1
        else:
            if open_index is not None:
                episodes[open_index] = Episode(
                    episodes[open_index].alert,
                    {"snapshot_id": p["snapshot_id"], "window_end": p["window_end"],
                     "value": p["value"]},
                )
                open_index = None
            run = 0
    return episodes


def find_alerts(points, comparator, threshold: float, persistence: int) -> list[AlertCandidate]:
    """Return the alert candidate of each breach episode found by find_episodes."""
    return [e.alert for e in find_episodes(points, comparator, threshold, persistence)]


def _end_text(end) -> str:
    """Window end as ISO text."""
    return end.isoformat() if hasattr(end, "isoformat") else str(end)


def build_message(rule: dict, candidate: AlertCandidate) -> str:
    """Plain-language message for an alert: rule, metric value, threshold and run length."""
    return (
        f"{rule['name']}: {str(_plain(rule['metric'])).upper()} of '{rule['target']}' "
        f"was {candidate.value:.4f}, which is {_SYMBOL[_plain(rule['comparator'])]} "
        f"{rule['threshold']:g} for {candidate.run_length} consecutive window(s) "
        f"ending {_end_text(candidate.window_end)}."
    )


def build_recovery_message(rule: dict, recovery: dict) -> str:
    """Plain-language message for the moment a breached metric is back within its limit."""
    return (
        f"{rule['name']}: {str(_plain(rule['metric'])).upper()} of '{rule['target']}' "
        f"was {recovery['value']:.4f} at the window ending {_end_text(recovery['window_end'])}, "
        f"no longer {_SYMBOL[_plain(rule['comparator'])]} {rule['threshold']:g}. "
        f"The breach that raised the alert has ended."
    )