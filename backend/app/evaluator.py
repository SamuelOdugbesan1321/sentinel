"""Policy-rule evaluation (Status Update 6).

Pure functions: no database and no web imports, so they can be tested
against hand-computed series. The database side lives in alerting.py.

A window breaches a rule when  value <comparator> threshold  is true.
An alert is raised when the breach has lasted `persistence` consecutive
windows. A longer breach raises that one alert only; a window that does not
breach resets the count, and a later breach starts a new episode.
"""
from dataclasses import dataclass

from .rules import Comparator

_SYMBOL = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


def _plain(x):
    """Enum member or plain string -> plain string."""
    return getattr(x, "value", x)


def is_breach(value: float, comparator, threshold: float) -> bool:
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
    snapshot_id: object
    window_end: object
    value: float
    run_length: int


def find_alerts(points, comparator, threshold: float, persistence: int) -> list[AlertCandidate]:
    """points: dicts with snapshot_id, window_end, value; oldest first."""
    if persistence < 1:
        raise ValueError("persistence must be at least 1")
    found = []
    run = 0
    for p in points:
        if is_breach(p["value"], comparator, threshold):
            run += 1
            if run == persistence:
                found.append(
                    AlertCandidate(p["snapshot_id"], p["window_end"], p["value"], run)
                )
        else:
            run = 0
    return found


def build_message(rule: dict, candidate: AlertCandidate) -> str:
    end = candidate.window_end
    end_text = end.isoformat() if hasattr(end, "isoformat") else str(end)
    return (
        f"{rule['name']}: {str(_plain(rule['metric'])).upper()} of '{rule['target']}' "
        f"was {candidate.value:.4f}, which is {_SYMBOL[_plain(rule['comparator'])]} "
        f"{rule['threshold']:g} for {candidate.run_length} consecutive window(s) "
        f"ending {end_text}."
    )