"""Weekly lock-in estimates for one player and for a legal lineup."""

from datetime import UTC, date, datetime
from random import Random

import pytest

from sleeper_manager.decisions.lineup import AssignmentCandidate, maximum_weight_assignment
from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.domain.nba import GameStatus, ScheduledGame, SourceMetadata
from sleeper_manager.trades.models import PlayerOutlook
from sleeper_manager.trades.weeks import games_by_week, player_week, team_week, week_start

NOW = datetime(2026, 12, 22, 18, tzinfo=UTC)
SLOTS = ("PG", "SG", "G", "SF", "PF", "F", "C", "UTIL", "UTIL")
MONDAY, WEDNESDAY, FRIDAY = date(2027, 1, 4), date(2027, 1, 6), date(2027, 1, 8)


def _outlook(player_id: str = "1", **changes: object) -> PlayerOutlook:
    values: dict[str, object] = {
        "player_id": player_id,
        "name": "Player",
        "positions": ("PG",),
        "team": "den",
        "level": 40.0,
        "spread": 10.0,
        "play_rate": 1.0,
        "returns_on": None,
        "return_source": None,
        **changes,
    }
    return PlayerOutlook(**values)  # type: ignore[arg-type]


def _game(start: datetime, status: GameStatus = GameStatus.SCHEDULED) -> ScheduledGame:
    return ScheduledGame(
        provider_id=start.isoformat(),
        start_time=start,
        status=status,
        home_team_id="7",
        away_team_id="8",
        status_detail=None,
        source=SourceMetadata("espn", "g", NOW),
    )


def test_player_out_until_midweek_counts_only_later_games() -> None:
    returning = _outlook(returns_on=date(2027, 1, 9), return_source="espn")
    games = (date(2027, 1, 7), date(2027, 1, 10))

    assert player_week(returning, games) == player_week(_outlook(), (date(2027, 1, 10),))
    assert player_week(returning, (date(2027, 1, 9),)).mean > 0
    assert player_week(returning, games[:1]) == Finish(0.0, 0.0)


def test_more_games_raise_the_locked_mean() -> None:
    one, two, three = (
        player_week(_outlook(), (MONDAY, WEDNESDAY, FRIDAY)[:count]).mean for count in (1, 2, 3)
    )

    assert one == pytest.approx(40.0, abs=0.1)
    assert one < two < three


def test_missed_final_game_scores_zero() -> None:
    healthy = player_week(_outlook(), (MONDAY,))

    assert player_week(_outlook(play_rate=0.5), (MONDAY,)).mean == pytest.approx(
        healthy.mean / 2, rel=0.01
    )


def test_level_factor_scales_the_whole_week() -> None:
    base = player_week(_outlook(play_rate=0.8), (MONDAY, FRIDAY))
    scaled = player_week(_outlook(play_rate=0.8), (MONDAY, FRIDAY), level_factor=0.5)

    assert scaled.mean == pytest.approx(base.mean / 2)
    assert scaled.variance == pytest.approx(base.variance / 4)


def test_no_scores_fall_below_zero() -> None:
    assert player_week(_outlook(level=2.0, spread=20.0), (MONDAY,)).mean > 2.0


def test_team_week_matches_exhaustive_assignment() -> None:
    random = Random(20261222)
    positions = (("PG",), ("PG", "SG"), ("SG", "SF"), ("SF", "PF"), ("PF", "C"), ("C",), ("PF",))
    for _ in range(50):
        roster = [
            (
                _outlook(str(index), positions=random.choice(positions)),
                Finish(round(random.uniform(0, 60), 3), random.uniform(1, 200)),
            )
            for index in range(random.randint(6, 13))
        ]
        exhaustive = maximum_weight_assignment(
            [
                AssignmentCandidate(outlook.player_id, outlook.player_id, finish.mean, eligible)
                for outlook, finish in roster
                for eligible in (outlook.positions,)
            ],
            SLOTS,
        )

        assert team_week(roster, SLOTS).mean == pytest.approx(exhaustive.score, abs=1e-6)


def test_team_week_leaves_unfillable_slots_empty() -> None:
    roster = [
        (_outlook(str(index), positions=("PG", "SG", "SF", "PF")), Finish(10.0 + index, 4.0))
        for index in range(12)
    ]

    finish = team_week(roster, SLOTS)

    assert finish.mean == pytest.approx(sum(10.0 + index for index in range(4, 12)))
    assert finish.variance == pytest.approx(8 * 4.0)


def test_week_start() -> None:
    assert week_start(10, current_week=10, now=NOW) == date(2026, 12, 21)
    assert week_start(22, current_week=10, now=NOW) == date(2027, 3, 15)


def test_week_start_uses_eastern_days() -> None:
    sunday_night = datetime(2026, 12, 28, 3, tzinfo=UTC)

    assert week_start(10, current_week=10, now=sunday_night) == date(2026, 12, 21)


def test_games_by_week_uses_eastern_dates_and_known_team_codes() -> None:
    schedules = {
        "GS": (
            _game(datetime(2026, 12, 29, 3, tzinfo=UTC)),
            _game(datetime(2027, 1, 4, 0, 30, tzinfo=UTC)),
            _game(datetime(2027, 1, 5, 0, tzinfo=UTC)),
            _game(datetime(2026, 12, 31, 0, tzinfo=UTC), GameStatus.POSTPONED),
        )
    }

    games = games_by_week(schedules, weeks=(11, 12), current_week=10, now=NOW)

    assert games == {
        ("gsw", 11): (date(2026, 12, 28), date(2027, 1, 3)),
        ("gsw", 12): (date(2027, 1, 4),),
    }
