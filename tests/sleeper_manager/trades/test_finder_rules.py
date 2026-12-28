"""Fit labels and package parity at every boundary, in tenths of a displayed point."""

import pytest

from sleeper_manager.trades.finder_rules import (
    acceptable_drops,
    fit,
    package_total,
    parity,
    tenths,
)


@pytest.mark.parametrize(
    ("mine", "theirs", "expected"),
    [
        (40, 25, "strong"),
        (40, 10, "good"),
        (40, -10, "good"),
        (40, -11, None),
        (11, 11, "strong"),
        (11, 10, "good"),
        (11, 0, "good"),
        (11, -10, "good"),
        (11, -11, None),
        (10, 10, None),
        (0, 0, None),
        (-10, -10, None),
        (-40, -40, None),
    ],
)
def test_fit_is_the_same_from_either_side(mine: int, theirs: int, expected: str | None) -> None:
    assert fit(mine, theirs) == expected
    assert fit(theirs, mine) == expected


@pytest.mark.parametrize(
    ("mine", "theirs", "expected"),
    [
        (1000, 1000, (True, 0.0)),
        (1000, 900, (True, 0.0)),
        (1000, 899, (True, pytest.approx(0.01 / 1.5))),
        (1000, 825, (True, 0.5)),
        (750, 1000, (True, 1.0)),
        (1000, 749, (False, 0.0)),
        (4, 3, (True, 1.0)),
        (1000, 0, (False, 0.0)),
        (0, 0, (False, 0.0)),
        (-100, -100, (False, 0.0)),
        (100, -100, (False, 0.0)),
    ],
)
def test_parity_is_the_same_from_either_side(
    mine: int, theirs: int, expected: tuple[bool, float]
) -> None:
    assert parity(mine, theirs) == expected
    assert parity(theirs, mine) == expected


def test_penalty_only_rises_with_the_gap() -> None:
    bands = [parity(1000, 1000 - gap)[1] for gap in range(251)]

    assert bands == sorted(bands)
    assert (bands[100], bands[250]) == (0.0, 1.0)


def test_package_total_sums_displayed_tenths_without_float_drift() -> None:
    assert package_total(("a", "b", "c"), {"a": 0.1, "b": 0.2, "c": -0.1}) == 2
    assert package_total(("a", "b"), {"a": 40.0, "b": -3.5}) == 365


@pytest.mark.parametrize("values", [{"a": 10.0}, {"a": 10.0, "b": None}])
def test_missing_price_leaves_the_package_without_a_total(values: dict[str, float | None]) -> None:
    assert package_total(("a", "b"), values) is None


@pytest.mark.parametrize(("shown", "expected"), [(1.0, 10), (-1.0, -10), (1.1, 11), (0.3, 3)])
def test_tenths_reads_a_displayed_number(shown: float, expected: int) -> None:
    assert tenths(shown) == expected


@pytest.mark.parametrize(
    ("give", "get", "untouchable", "mine", "theirs", "expected"),
    [
        ("a", "x", "", "", "", True),
        ("a", "x", "", "b", "", False),
        ("ab", "xy", "", "", "z", False),
        ("a", "xy", "", "b", "", True),
        ("a", "xy", "b", "b", "", False),
        ("a", "xy", "", "y", "", False),
        ("ab", "x", "", "", "z", True),
        ("ab", "x", "", "", "b", False),
        ("ab", "x", "z", "", "z", False),
    ],
)
def test_only_uneven_swaps_may_drop_and_never_an_untouchable_player(
    give: str, get: str, untouchable: str, mine: str, theirs: str, expected: bool
) -> None:
    """Each letter is one player."""
    assert acceptable_drops(give, get, untouchable, mine, theirs) is expected
