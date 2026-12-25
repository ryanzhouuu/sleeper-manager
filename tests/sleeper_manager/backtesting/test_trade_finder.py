"""The search benchmark compares against an independent exhaustive reference."""

import pytest

from sleeper_manager.backtesting.trade_finder import (
    Case,
    exhaustive,
    recovery,
    scale_cases,
    small_cases,
    top_groups,
)
from sleeper_manager.backtesting.trade_finder_league import SMALL_SLOTS, synthetic_league
from sleeper_manager.trades.finder import SearchLimits, find_trades
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS
from tests.sleeper_manager.trades.fake_sources import NOW


def test_recovery_compares_distinct_leading_groups() -> None:
    assert recovery(["a", "a", "b"], ["a", "c"], 2) == 0.5
    assert recovery(["a", "b", "c"], ["c", "b", "a"], 2) == 0.5
    assert recovery(["a"], [], 5) == 0.0
    assert recovery([], ["a"], 5) is None
    assert recovery([], [], 5) is None


def test_synthetic_league_is_deterministic_and_priced() -> None:
    first = synthetic_league(3, [5, 4, 4], SMALL_SLOTS, free_agents=4)

    assert first == synthetic_league(3, [5, 4, 4], SMALL_SLOTS, free_agents=4)
    assert [len(first.mine.active), *(len(t.active) for t in first.opponents.values())] == [5, 4, 4]
    assert all(value is not None for value in first.values.values())


@pytest.mark.parametrize("seed", [20, 21])
def test_unlimited_search_agrees_with_every_exhaustively_graded_offer(seed: int) -> None:
    inputs = synthetic_league(seed, [4, 4, 4], SMALL_SLOTS, free_agents=4)
    case = Case("shop", seed, (4, 4, 4), SMALL_SLOTS, 4, give=(1,))
    request = case.request(inputs)

    reference = exhaustive(request, inputs, NOW)
    result = find_trades(
        request,
        inputs,
        settings=DEFAULT_SETTINGS,
        computed_at=NOW,
        limits=SearchLimits(10_000, 0.5, 1e9, 1e9),
        started=0.0,
        clock=lambda: 0.0,
    )

    known = {(o.opponent, o.give, o.get): o for o in reference}
    assert len(known) == len(reference) >= result["verified"] > 0
    for offer in result["offers"]:
        draft = offer["draft"]
        match = known[draft["their_roster_id"], tuple(draft["give"]), tuple(draft["get"])]
        assert (match.fit, match.group, list(match.grades)) == (
            offer["fit"],
            offer["group"],
            offer["grades"],
        )
    found = [offer["group"] for offer in result["offers"]]
    assert recovery(top_groups(reference, 0.5), found, 5) in (None, 1.0)


def test_suites_name_distinct_cases_and_hold_some_out() -> None:
    small, scale = small_cases(), scale_cases()

    assert len({(c.name, c.seed) for c in small}) == len(small)
    assert {c.held_out for c in small} == {True, False}
    assert any(len(c.sizes) == 12 and set(c.sizes) == {15} for c in scale)
    assert any(len(set(c.sizes)) > 1 for c in scale)
