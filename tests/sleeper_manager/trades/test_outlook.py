"""Levels, spread, and availability are estimated from forecasts and played games."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.outlook import (
    DEFAULT_SETTINGS,
    RECENT_SETTINGS,
    LevelSource,
    OutlookSettings,
    PlayerHistory,
    forecast_level,
    game_spread,
    observed_extras,
    play_rate,
    player_level,
    player_outlook,
)

SETTINGS = OutlookSettings(
    blend_games=10,
    spread_scale=2.0,
    spread_power=0.5,
    league_play_rate=0.9,
    play_rate_games=10,
    level_error_sd=0.1,
    absence_start=0.03,
    absence_end=0.4,
    team_scale=1.0,
)
POLICY = ScoringPolicy(
    points=0.5,
    rebounds=1,
    turnovers=-1,
    double_double=2,
    technical_foul=-2,
    bonus_40_points=3,
)


def _rows(results: str) -> list[GameRow]:
    """``P`` played, ``m`` missed, one game every other day."""
    return [
        GameRow("1", 1, date(2026, 10, 20) + timedelta(days=2 * index), "den", points)
        for index, points in enumerate(30.0 if result == "P" else None for result in results)
    ]


def test_blend_weighs_season_average_by_games_played() -> None:
    level = player_level(40.0, [30.0] * 10, 0.0, LevelSource.BLEND, SETTINGS)

    assert level == pytest.approx(35.0)


def test_recent_games_can_weigh_more_in_the_season_average() -> None:
    """A half-life of one game gives weights of 1/4, 1/2 and 1."""
    recent = replace(SETTINGS, recent_half_life=1.0)
    games = [10.0, 20.0, 40.0]
    average = (10 / 4 + 20 / 2 + 40) / 1.75

    assert player_level(None, games, 0.0, LevelSource.BLEND, recent) == pytest.approx(average)
    assert player_level(9.0, games, 0.0, LevelSource.SEASON, recent) == pytest.approx(average)
    assert player_level(9.0, games, 0.0, LevelSource.FORECAST, recent) == 9.0
    blended = player_level(9.0, games, 0.0, LevelSource.BLEND, recent)
    assert blended == pytest.approx((3 * average + 10 * 9) / 13)


def test_recent_settings_give_the_last_eight_games_about_half() -> None:
    changed = replace(RECENT_SETTINGS, recent_half_life=None)
    share = player_level(None, [0.0] * 20 + [1.0] * 8, 0.0, LevelSource.BLEND, RECENT_SETTINGS)

    assert changed == DEFAULT_SETTINGS
    assert share == pytest.approx(0.55, abs=0.01)


def test_games_are_weighed_by_date_not_by_the_order_they_arrive() -> None:
    rows = [
        replace(row, points=points)
        for row, points in zip(_rows("PPmP"), (10.0, 20.0, None, 40.0), strict=True)
    ]

    assert PlayerHistory(tuple(reversed(rows)), 0.0).scores() == [10.0, 20.0, 40.0]


def test_level_falls_back_to_the_source_that_exists() -> None:
    assert player_level(40.0, [], 1.5, LevelSource.BLEND, SETTINGS) == 41.5
    assert player_level(None, [30.0, 20.0], 1.5, LevelSource.BLEND, SETTINGS) == 25.0
    assert player_level(None, [30.0], 0.0, LevelSource.FORECAST, SETTINGS) == 30.0
    assert player_level(40.0, [], 1.5, LevelSource.SEASON, SETTINGS) == 41.5
    assert player_level(None, [], 0.0, LevelSource.BLEND, SETTINGS) is None


def test_single_source_levels_ignore_the_other_source() -> None:
    games = [30.0] * 10

    assert player_level(40.0, games, 1.0, LevelSource.FORECAST, SETTINGS) == 41.0
    assert player_level(40.0, games, 1.0, LevelSource.SEASON, SETTINGS) == 30.0


def test_forecast_level_uses_league_weights_and_ignores_other_fields() -> None:
    stats = {"pts": 20.0, "reb": 8.0, "to": 2.0, "dd": 0.25, "adp_std": 67.7, "gp": 1.0}

    assert forecast_level(stats, POLICY) == pytest.approx(16.5)


def test_extras_average_unforecast_scoring_and_shrink_with_few_games() -> None:
    games = [{"min": 30.0, "pts": 41.0, "reb": 11.0, "tf": 1.0}, {"min": 30.0, "pts": 10.0}]

    assert observed_extras(games, POLICY) == pytest.approx((3 - 2) / 2 * 2 / 12)
    assert observed_extras([], POLICY) == 0.0


def test_long_absence_does_not_lower_play_rate() -> None:
    assert play_rate(_rows("P" * 10 + "m" * 5), SETTINGS) == play_rate(_rows("P" * 10), SETTINGS)
    assert play_rate(_rows("P" * 5 + "m" * 3 + "P" * 5), SETTINGS) == play_rate(
        _rows("P" * 10), SETTINGS
    )


def test_scattered_misses_lower_play_rate() -> None:
    assert play_rate(_rows("PPmPPmmPPP"), SETTINGS) == pytest.approx((7 + 9) / 20)
    assert play_rate([], SETTINGS) == pytest.approx(0.9)


def test_play_rate_reads_rows_in_date_order() -> None:
    rows = _rows("PmPmPmPPPP")

    assert play_rate(sorted(rows, key=lambda row: row.points is None), SETTINGS) == play_rate(
        rows, SETTINGS
    )


def test_spread_grows_with_level() -> None:
    assert game_spread(25.0, SETTINGS) == pytest.approx(10.0)
    assert game_spread(-1.0, SETTINGS) == 0.0


def test_player_outlook_combines_the_estimates() -> None:
    outlook = player_outlook(
        "1",
        "Luka Dončić",
        ("PG",),
        "lal",
        PlayerHistory(tuple(_rows("P" * 10)), extras=1.0),
        39.0,
        source=LevelSource.BLEND,
        settings=SETTINGS,
        returns_on=date(2027, 1, 9),
        return_source="espn",
    )

    assert outlook is not None
    assert outlook.name == "Luka Dončić"
    assert outlook.level == pytest.approx(35.0)
    assert outlook.spread == pytest.approx(game_spread(35.0, SETTINGS))
    assert outlook.play_rate == pytest.approx(0.95)
    assert (outlook.returns_on, outlook.return_source) == (date(2027, 1, 9), "espn")


def test_player_without_any_estimate_has_no_outlook() -> None:
    history = PlayerHistory(tuple(_rows("mm")), extras=0.0)

    assert (
        player_outlook(
            "1", "Rookie", ("C",), None, history, None, source=LevelSource.BLEND, settings=SETTINGS
        )
        is None
    )
