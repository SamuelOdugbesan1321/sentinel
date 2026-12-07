"""Tests for demographic parity difference (fairness.py)."""

import pytest

from app.drift import InsufficientData
from app.fairness import demographic_parity_difference, dpd_from_records

NAN = float("nan")


def make(**groups):
    """make(A=(8, 10), B=(5, 10)) -> outcomes and groups with 8 of 10 positive in A ..."""
    outcomes, labels = [], []
    for name, (positive, total) in groups.items():
        outcomes += [1] * positive + [0] * (total - positive)
        labels += [name] * total
    return outcomes, labels


def test_hand_computed_two_group_example():
    # Group A: 8 of 10 get outcome 1 -> 0.8.  Group B: 5 of 10 -> 0.5.
    # DPD = 0.8 - 0.5 = 0.3
    outcomes, groups = make(A=(8, 10), B=(5, 10))
    result = demographic_parity_difference(outcomes, groups, min_group_size=10)
    assert result.rates == {"A": 0.8, "B": 0.5}
    assert result.dpd == pytest.approx(0.3, abs=1e-12)
    assert (result.highest, result.lowest) == ("A", "B")


def test_hand_computed_three_group_example():
    # Rates 0.8, 0.5 and 0.6. DPD is the highest minus the lowest, 0.8 - 0.5 = 0.3,
    # whatever the middle group does.
    outcomes, groups = make(A=(8, 10), B=(5, 10), C=(6, 10))
    result = demographic_parity_difference(outcomes, groups, min_group_size=10)
    assert result.dpd == pytest.approx(0.3, abs=1e-12)
    assert (result.highest, result.lowest) == ("A", "B")
    assert result.rates["C"] == 0.6


def test_equal_rates_give_zero():
    outcomes, groups = make(A=(6, 20), B=(3, 10))
    assert demographic_parity_difference(outcomes, groups, min_group_size=10).dpd == 0


def test_one_group_always_one_and_the_other_never_gives_one():
    outcomes, groups = make(A=(10, 10), B=(0, 10))
    assert demographic_parity_difference(outcomes, groups, min_group_size=10).dpd == 1.0


def test_dpd_does_not_depend_on_which_outcome_is_called_positive():
    outcomes, groups = make(A=(8, 10), B=(5, 10))
    flipped = [1 - o for o in outcomes]
    a = demographic_parity_difference(outcomes, groups, min_group_size=10)
    b = demographic_parity_difference(flipped, groups, min_group_size=10)
    assert a.dpd == pytest.approx(b.dpd, abs=1e-12)
    assert (b.highest, b.lowest) == ("B", "A")  # the roles swap


def test_record_order_and_label_type_do_not_matter():
    outcomes, groups = make(A=(8, 10), B=(5, 10))
    pairs = sorted(zip(outcomes, groups), key=lambda p: (p[0] * 7 + len(p[1])) % 5)
    shuffled_o, shuffled_g = [p[0] for p in pairs], [p[1] for p in pairs]
    assert demographic_parity_difference(shuffled_o, shuffled_g, min_group_size=10).dpd == \
        pytest.approx(0.3, abs=1e-12)
    numeric_groups = [1 if g == "A" else 2 for g in groups]
    assert demographic_parity_difference(outcomes, numeric_groups, min_group_size=10).dpd == \
        pytest.approx(0.3, abs=1e-12)


def test_small_groups_are_left_out_and_reported():
    # Group C has 3 records, all with outcome 1. Included, it would make DPD 1.0 - 0.4.
    outcomes, groups = make(A=(20, 40), B=(30, 40), C=(3, 3))
    result = demographic_parity_difference(outcomes, groups)  # default minimum is 30
    assert result.small_groups == ("C",)
    assert set(result.rates) == {"A", "B"}
    assert result.dpd == pytest.approx(0.75 - 0.5, abs=1e-12)
    assert result.sizes == {"A": 40, "B": 40, "C": 3}
    assert result.n_used == 80


def test_fewer_than_two_usable_groups_is_insufficient():
    outcomes, groups = make(A=(20, 40))
    with pytest.raises(InsufficientData):
        demographic_parity_difference(outcomes, groups)
    outcomes, groups = make(A=(20, 40), B=(1, 5))  # B is too small
    with pytest.raises(InsufficientData):
        demographic_parity_difference(outcomes, groups)
    with pytest.raises(InsufficientData):
        demographic_parity_difference([], [])


def test_missing_groups_and_outcomes_are_left_out_and_counted():
    outcomes, groups = make(A=(8, 10), B=(5, 10))
    outcomes += [1, None, NAN, 0]
    groups += [None, "A", "B", NAN]
    result = demographic_parity_difference(outcomes, groups, min_group_size=10)
    assert result.n_missing == 4
    assert result.dpd == pytest.approx(0.3, abs=1e-12)
    assert result.sizes == {"A": 10, "B": 10}


def test_invalid_input_is_rejected():
    with pytest.raises(ValueError):
        demographic_parity_difference([1, 0], ["A"])
    with pytest.raises(ValueError):
        demographic_parity_difference([1, 2], ["A", "B"], min_group_size=1)


def test_dpd_from_records_uses_the_stored_record_shape():
    records = []
    for i in range(40):
        records.append({"decision_outcome": 1 if i < 30 else 0,
                        "protected_attrs": {"sex": "M", "age_group": "25_plus"}})
    for i in range(40):
        records.append({"decision_outcome": 1 if i < 20 else 0,
                        "protected_attrs": {"sex": "F", "age_group": "25_plus"}})
    records.append({"decision_outcome": 1, "protected_attrs": None})  # no attributes
    sex = dpd_from_records(records, "sex")
    assert sex.rates == {"F": 0.5, "M": 0.75}
    assert sex.dpd == pytest.approx(0.25, abs=1e-12)
    assert sex.n_missing == 1
    with pytest.raises(InsufficientData):  # one age group only: nothing to compare
        dpd_from_records(records, "age_group")
    with pytest.raises(InsufficientData):  # attribute that was never stored
        dpd_from_records(records, "religion")
