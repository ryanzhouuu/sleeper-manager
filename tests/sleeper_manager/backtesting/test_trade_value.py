"""Counterfactual lineups are chosen without knowledge of realized results."""

from datetime import date
from itertools import combinations

import pytest

from sleeper_manager.backtesting.trade_value import Price, ceiling, impacts, percentiles, rating
from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.models import GameRow, PlayerOutlook
from sleeper_manager.trades.outlook import PlayerHistory
from sleeper_manager.trades.weeks import team_week


def test_prices_use_a_replacement_zero_and_preserve_package_sums() -> None:
    price = Price(18.0, 83.25)
    assert price.display() == 60
    assert price.display("rating") == 83.2
    assert price.display("replacement") == 18
    assert Price(-9, 5).scaled + price.scaled == Price(9, 42).scaled
    assert Price(36, 99).scaled == 120
    assert Price(0, 30).scaled == 0


def test_rating_keeps_ties_neutral_and_renormalizes() -> None:
    assert percentiles({"a": 4, "b": 6, "c": 6}) == {"a": 0, "b": 75, "c": 75}
    assert percentiles({"a": 4}) == {"a": 50}
    assert rating([0, 100, 0, 0, 0, 0]) == 20
    assert rating([60, 60, 60, 60, 60, 0], (35, 20, 15, 12, 10, 0)) == 60
    with pytest.raises(ValueError):
        rating([1] * 6, (0,) * 6)


def test_ceiling_excludes_missed_appearances_and_shrinks_short_samples() -> None:
    history = PlayerHistory(
        tuple(
            GameRow("p", 1, date(2025, 1, i), "A", points)
            for i, points in enumerate((None, 0.0, 100.0), 1)
        ),
        0,
    )
    prior = ceiling(PlayerHistory((), 0), 30, 10)
    assert prior < ceiling(history, 30, 10) < 90


def test_displacement_matches_legal_lineup_optimizer() -> None:
    slots = ("PG", "SG", "F", "UTIL")
    pos = {
        "a": ("PG", "SG"),
        "b": ("PG",),
        "c": ("C",),
        "d": ("SF",),
        "e": ("PF", "SG"),
        "f": ("C",),
        "g": ("PF",),
        "h": ("PG",),
    }
    scores = dict(zip(pos, [43.0, 37.0, 42.0, 18.0, 25.0, 26.0, 33.0, 40.0], strict=True))

    def total(team: tuple[str, ...]) -> float:
        return team_week(
            [
                (PlayerOutlook(p, p, pos[p], None, 1, 1, 1, None, None), Finish(scores[p], 0))
                for p in team
            ],
            slots,
        ).mean

    for size in range(6):
        for team in combinations("abcde", size):
            got = impacts([team], slots, pos, scores, scores, "f", ("g", "h"))
            for p in got:
                assert got[p] == pytest.approx(total((*team, p)) - total((*team, "f")))


def test_bench_surprises_stay_on_bench_and_missing_results_are_unknown() -> None:
    pos = {p: ("PG",) for p in "abcdef"}
    forecast = {"a": 30.0, "b": 35.0, "c": 26.0, "d": 28.0, "e": 39.0, "f": 40.0}
    actual = {"a": 40.0, "b": 20.0, "c": 60.0, "d": 30.0, "f": 0.0}
    result = impacts([("a",)], ("PG",), pos, forecast, actual, "d", tuple("abcef"))
    assert result == {"b": -20, "c": 0, "f": -40}
