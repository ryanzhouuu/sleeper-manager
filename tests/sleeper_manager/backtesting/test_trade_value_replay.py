"""Verify price cutoffs, scoring units and paired selection without league payloads."""

from datetime import date, timedelta

import pytest

from sleeper_manager.backtesting.trade_injuries import Evidence
from sleeper_manager.backtesting.trade_value_data import Week, draft, weeks
from sleeper_manager.backtesting.trade_value_metrics import (
    accuracy,
    grid,
    rank_utility,
    summarize,
    tune,
)
from sleeper_manager.backtesting.trade_value_replay import Window, average, replay
from sleeper_manager.trades.models import GameRow

POSITIONS = {p: ("PG",) for p in "abcdef"}
TEAMS = (("a", "b"), ("c", "d"))
MONDAY = date(2026, 1, 5)


def _weeks(final: float) -> list[Week]:
    rows = []
    for week in (1, 2, 3):
        for i, p in enumerate(POSITIONS):
            day = MONDAY + timedelta(weeks=week - 1)
            score = 60.0 - i * 7
            if week == 3 and p == "a":
                score = final
            rows.append(GameRow(p, week, day, "cle", score, 30))
    return list(weeks(rows, Evidence(), 3))


def _run(final: float) -> Window:
    return replay(_weeks(final), TEAMS, ("PG",), POSITIONS, 3)


def test_realized_scores_do_not_change_cutoff_prices() -> None:
    win, loss = _run(90), _run(0)
    assert len(win.cases) == win.candidates == 4
    assert [c.price for c in win.cases] == [c.price for c in loss.cases]
    assert [c.forecasts for c in win.cases] == [c.forecasts for c in loss.cases]
    assert win.cases[0].actual - loss.cases[0].actual == 45
    assert loss.cases[0].price.replacement == loss.cases[0].forecasts["marginal"]
    assert win.cases[1].forecasts["current"] > win.cases[1].price.replacement


def test_playoffs_weight_scheduled_weeks_once() -> None:
    inputs = _weeks(90)
    assert average([20, 40], inputs, 3, 1) == pytest.approx(100 / 3)
    assert average([20, 40], inputs, 4, 1) == 30
    with pytest.raises(ValueError, match="free agent"):
        replay(inputs, [tuple("abc"), tuple("def")], ("PG",), POSITIONS, 3)
    with pytest.raises(ValueError, match="draft pool"):
        draft(inputs[0].players, POSITIONS)


def test_packages_score_joint_starters_only() -> None:
    window = replay(_weeks(90), [("a",), ("b",), ("c",), ("d",)], ("PG",), POSITIONS, 3)
    assert len(window.packages) == 250
    assert all(actual >= 0 for actual, _, _ in window.packages)
    stats = summarize([window], None)
    assert stats["decisive_packages"] > 0
    assert stats["marginal_package_pct"] == 100


def test_tuning_credits_foregone_points_and_half_of_ties() -> None:
    assert rank_utility([2, 5, 8], [1, 2, 3]) == 7
    assert rank_utility([2, 5, 8], [1, 1, 1]) == 5
    assert accuracy([(1, 1), (1, 0), (0, 1)]) == 75
    assert all(sum(w) == 100 and w[1] > w[-1] for w in grid())
    weights = tune([_run(90)])
    assert weights in grid()


def test_week_alignment_and_duplicate_validation() -> None:
    row = GameRow("a", 1, MONDAY, "cle", 10.0, 20)
    with pytest.raises(ValueError, match="Duplicate"):
        list(weeks([row, row], Evidence(), 2))
    with pytest.raises(ValueError, match="missing"):
        list(weeks([row], Evidence(), 2))


def test_uncleared_player_is_neither_owned_nor_available() -> None:
    inputs = _weeks(90)
    window = replay(inputs, TEAMS, ("PG",), POSITIONS, 3, blocked=frozenset({"e"}))
    assert window.benchmark == "f"
    assert window.candidates == 4
    assert _run(90).benchmark == "e"
