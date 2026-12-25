"""The quick lineup must score every roster exactly as the reference lineup does."""

from dataclasses import replace
from random import Random

import pytest

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.futures import draw_futures
from sleeper_manager.trades.lineups import Lineups
from sleeper_manager.trades.models import TeamRoster
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, LevelSource
from sleeper_manager.trades.team_totals import team_totals
from sleeper_manager.trades.weeks import team_week
from tests.sleeper_manager.trades.finder_support import league

SLOTS = ("PG", "SG", "G", "SF", "PF", "F", "C", "UTIL", "UTIL")
POSITIONS = (("PG",), ("PG", "SG"), ("SG", "SF"), ("SF", "PF"), ("PF", "C"), ("C",))


def test_seated_player_shifts_so_a_second_one_fits() -> None:
    lineups = Lineups(("G", "PG"))
    guard, point = lineups.mask(("SG",)), lineups.mask(("PG",))

    assert lineups.total([(30.0, point), (20.0, guard)]) == 50.0
    assert lineups.total([(30.0, guard), (20.0, guard)]) == 30.0


def test_players_who_score_nothing_or_fit_nowhere_add_nothing() -> None:
    lineups = Lineups(("PG", "UTIL"))

    assert lineups.total([]) == 0.0
    assert lineups.total([(0.0, lineups.mask(("PG",)))]) == 0.0
    assert Lineups(("PG",)).total([(10.0, 0)]) == 0.0


@pytest.mark.parametrize("seed", range(20))
def test_team_totals_equal_the_reference_lineup(seed: int) -> None:
    random = Random(seed)
    players = [f"p{i}" for i in range(16)]
    inputs = league(
        {6: players, 3: ("x",)},
        {**{p: random.choice([random.uniform(1, 50), 12.0]) for p in players}, "x": 1.0},
        slots=SLOTS,
    )
    blend = {
        p: replace(o, positions=random.choice(POSITIONS))
        for p, o in inputs.league.outlooks[LevelSource.BLEND].items()
    }
    data = replace(
        inputs.league, outlooks={**inputs.league.outlooks, LevelSource.BLEND: blend}, slots=SLOTS
    )
    weekly = inputs.weekly[LevelSource.BLEND]
    futures = draw_futures(
        {p: o.level for p, o in blend.items()},
        data.weeks,
        count=5,
        seed=seed,
        settings=DEFAULT_SETTINGS,
    )
    active, reserve = tuple(players[:13]), (players[13], "unknown")
    expected = [
        [
            0.9
            * team_week(
                [
                    (
                        blend[p],
                        Finish(weekly[p][i].mean * future.level_factor[p], weekly[p][i].variance),
                    )
                    for p in (*active, *reserve)
                    if p in blend and week not in future.absent_weeks[p]
                ],
                SLOTS,
            ).mean
            for i, week in enumerate(data.weeks)
        ]
        for future in futures
    ]

    totals = team_totals(
        TeamRoster(6, "Mine", active, reserve), data, LevelSource.BLEND, weekly, futures, 0.9
    )

    assert [list(row) for row in totals] == [pytest.approx(row) for row in expected]
