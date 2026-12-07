"""Fairness metrics, first metric: demographic parity difference (DPD).

For each group of a protected attribute (for example sex or age group) the selection
rate is the share of its decisions with decision_outcome = 1:

    rate(group) = decisions with outcome 1 in the group / all decisions in the group
    DPD         = highest group rate - lowest group rate

DPD is 0 when every group gets outcome 1 equally often and approaches 1 when one
group almost always gets it and another almost never. It looks only at the decisions
(not at whether they were correct), so it says "the groups are treated differently",
not "the model is wrong". For a credit model outcome 1 is an approval; for a fraud
model it is a flag, so a high rate there is the adverse outcome. Counting outcome 0
instead gives the same DPD (the rates become 1 - rate), so the value does not depend
on which outcome is called "positive".

Design decisions:
  * groups with fewer than min_group_size records are left out of the comparison and
    listed in `small_groups`: a rate from a handful of records is noise (3 records
    can only give 0, 1/3, 2/3 or 1) and would dominate the maximum;
  * records with a missing group or a missing outcome are left out and counted in
    `n_missing`;
  * fewer than two qualifying groups means there is nothing to compare, so
    InsufficientData is raised instead of returning 0.

This is only the first fairness metric. Thresholds and alerts are not decided yet.
Pure Python (standard library only).
"""
import math
from dataclasses import dataclass

from .drift import InsufficientData

MIN_GROUP_SIZE = 30


@dataclass(frozen=True)
class DpdResult:
    """Demographic parity difference with each group's rate and size and the groups with the highest and lowest rate."""
    dpd: float
    rates: dict  # group -> rate of outcome 1, for the groups that were compared
    sizes: dict  # group -> number of records, for every group (including small ones)
    highest: object  # group with the highest rate
    lowest: object  # group with the lowest rate
    small_groups: tuple  # groups left out because they had fewer than min_group_size
    n_used: int  # records in the compared groups
    n_missing: int  # records left out for a missing group or outcome


def _is_missing(value):
    """True for None and NaN."""
    return value is None or (isinstance(value, float) and math.isnan(value))


def demographic_parity_difference(outcomes, groups, min_group_size=MIN_GROUP_SIZE):
    """DPD of binary outcomes (0 or 1) across the values of one protected attribute.

    outcomes and groups are parallel lists: outcomes[i] is the decision for the
    record whose group is groups[i]."""
    if len(outcomes) != len(groups):
        raise ValueError("outcomes and groups must have the same length")

    counts, positives, n_missing = {}, {}, 0
    for outcome, group in zip(outcomes, groups):
        if _is_missing(outcome) or _is_missing(group):
            n_missing += 1
            continue
        if outcome not in (0, 1):
            raise ValueError(f"outcomes must be 0 or 1, got {outcome!r}")
        counts[group] = counts.get(group, 0) + 1
        positives[group] = positives.get(group, 0) + int(outcome)

    ordered = sorted(counts, key=str)
    big = [g for g in ordered if counts[g] >= min_group_size]
    small = tuple(g for g in ordered if counts[g] < min_group_size)
    if len(big) < 2:
        raise InsufficientData(
            f"{len(big)} group(s) with at least {min_group_size} records "
            f"(groups seen: {', '.join(f'{g}={counts[g]}' for g in ordered) or 'none'}); "
            "need at least 2 to compare"
        )

    rates = {g: positives[g] / counts[g] for g in big}
    highest = max(big, key=lambda g: rates[g])  # first in label order on a tie
    lowest = min(big, key=lambda g: rates[g])
    return DpdResult(
        dpd=rates[highest] - rates[lowest],
        rates=rates,
        sizes={g: counts[g] for g in ordered},
        highest=highest,
        lowest=lowest,
        small_groups=small,
        n_used=sum(counts[g] for g in big),
        n_missing=n_missing,
    )


def dpd_from_records(records, attribute, min_group_size=MIN_GROUP_SIZE):
    """DPD for one protected attribute over decision records.

    records: mappings with `decision_outcome` and `protected_attrs` (a dict or None),
    the shape in which decisions are stored. A record without the attribute counts
    as missing."""
    outcomes, groups = [], []
    for record in records:
        attrs = record.get("protected_attrs") or {}
        outcomes.append(record.get("decision_outcome"))
        groups.append(attrs.get(attribute))
    return demographic_parity_difference(outcomes, groups, min_group_size)
