"""Calibration compares weekly estimates with real scores without looking ahead."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from random import Random
from statistics import fmean

import pytest

from sleeper_manager.backtesting.trade_fit import absence_chances, fit_spread, level_error_points
from sleeper_manager.backtesting.trade_weeks import (
    SeasonHistory,
    TeamWeekCase,
    build_cases,
    calibrate,
    load_history,
    week_scales,
)
from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.outlook import OutlookSettings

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
SEASON_START = date(2026, 10, 19)


def _cases(actual: Callable[[float], float]) -> list[TeamWeekCase]:
    random = Random(4)
    cases = []
    for week in range(2, 10):
        for roster_id in range(1, 13):
            mean = random.uniform(350, 450)
            cases.append(
                TeamWeekCase(
                    roster_id=roster_id,
                    week=week,
                    expected=Finish(mean, 30.0**2),
                    actual=actual(mean),
                    prior_mean=335.0,
                )
            )
    return cases


def test_scale_recovers_a_constant_overestimate() -> None:
    report = calibrate(_cases(lambda mean: 0.8 * mean))

    assert report.cases == 96
    assert report.scale == pytest.approx(0.8)
    assert report.bias_share == pytest.approx(0.0, abs=1e-9)
    assert report.model_error == pytest.approx(0.0, abs=1e-9)
    assert report.points_gate is True
    assert report.odds_gate is False


def test_odds_gate_needs_the_expected_spread() -> None:
    random = Random(11)

    right = calibrate(_cases(lambda mean: 0.8 * mean + random.gauss(0, 24)))
    wide = calibrate(_cases(lambda mean: 0.8 * mean + random.gauss(0, 48)))

    assert right.residual_sd == pytest.approx(1.0, abs=0.2)
    assert right.points_gate and right.odds_gate
    assert wide.residual_sd > 1.2
    assert not wide.odds_gate


def test_scores_unrelated_to_the_estimate_fail_the_points_gate() -> None:
    random = Random(5)

    report = calibrate(_cases(lambda mean: random.uniform(325, 345)))

    assert report.model_error > report.baseline_error
    assert report.points_gate is False


def test_scale_for_a_week_excludes_that_week() -> None:
    cases = _cases(lambda mean: 0.8 * mean)
    changed = [replace(case, actual=999.0) if case.week == 5 else case for case in cases]

    before, after = week_scales(cases), week_scales(changed)

    assert after[5] == before[5]
    assert after[6] > before[6]


def _history(late_points: float) -> SeasonHistory:
    rows = []
    for index in range(9):
        week = index // 3 + 1
        played_on = SEASON_START + timedelta(days=7 * (week - 1) + 2 * (index % 3))
        for player in ("1", "2"):
            points = 20.0 + index if week == 1 else late_points
            rows.append((GameRow(player, week, played_on, "den", points), {"pts": points}))
    return SeasonHistory(
        games=tuple(rows),
        rosters={week: {6: ("1", "2")} for week in (1, 2, 3)},
        scores={week: {6: 40.0 + week} for week in (1, 2, 3)},
        positions={"1": ("PG",), "2": ("C",)},
        forecasts={},
        policy=ScoringPolicy(points=1),
        slots=("PG", "C"),
        first_monday=SEASON_START,
    )


def test_cases_use_only_earlier_games() -> None:
    low, high = (build_cases(_history(points), SETTINGS) for points in (5.0, 60.0))

    assert [case.week for case in low] == [2, 3]
    assert low[0] == high[0]
    assert low[1].expected != high[1].expected
    assert low[1].prior_mean == pytest.approx(41.5)


def test_player_who_missed_three_straight_team_games_counts_as_out() -> None:
    history = _history(30.0)
    games = tuple(
        (replace(row, points=None) if row.player_id == "2" and row.week == 2 else row, stats)
        for row, stats in history.games
    )

    healthy = build_cases(history, SETTINGS)[1].expected.mean
    short = build_cases(replace(history, games=games), SETTINGS)[1].expected.mean

    assert 0 < short < 0.6 * healthy


def test_fit_spread_recovers_a_power_curve() -> None:
    random = Random(9)
    players = [
        [random.gauss(level, 3.0 * level**0.4) for _ in range(400)] for level in (8, 15, 25, 40, 55)
    ]

    scale, power = fit_spread(players)

    assert power == pytest.approx(0.4, abs=0.06)
    assert scale * 25**power == pytest.approx(3.0 * 25**0.4, rel=0.05)


def test_level_error_removes_ordinary_game_luck() -> None:
    random = Random(3)
    errors = []
    for _ in range(4000):
        persistent = random.gauss(0, 4)
        luck = fmean(random.gauss(0, 10) for _ in range(20))
        errors.append((persistent + luck, 10.0, 20))

    assert level_error_points(errors) == pytest.approx(4.0, abs=0.2)


def test_absence_chances_count_weekly_changes() -> None:
    weeks = {"1": (True, True, False, False, True), "2": (True, True, True, True, True)}

    start, end = absence_chances(weeks)

    assert start == pytest.approx(1 / 6)
    assert end == pytest.approx(1 / 2)


def test_load_history_reads_saved_payloads(tmp_path: Path) -> None:
    def save(name: str, payload: object) -> None:
        (tmp_path / f"{name}.json").write_text(json.dumps(payload))

    row = {"player_id": "1", "week": 1, "date": "2026-10-20", "team": "DEN"}
    save(
        "league",
        {"roster_positions": ["PG", "BN"], "scoring_settings": {"pts": 1}, "season": "2026"},
    )
    save("players", {"1": {"fantasy_positions": ["PG"]}, "2": {"fantasy_positions": None}})
    for week in (1, 2):
        save(f"stats-{week}", [{**row, "week": week, "stats": {"min": 30.0, "pts": 21.0}}])
        save(f"matchups-{week}", [{"roster_id": 6, "players": ["1"], "points": 40.5}])
    save("forecast-2", {"persisted_at": "2026-10-24", "players": {"1": {"pts": 18.0}}})

    history = load_history(tmp_path, completed_weeks=(1, 2))

    assert history.slots == ("PG",)
    assert history.first_monday == SEASON_START
    assert history.positions["1"] == ("PG",)
    assert history.rosters[2] == {6: ("1",)}
    assert history.scores[1] == {6: 40.5}
    assert history.forecasts == {2: {"1": 18.0}}
    assert history.games[0][0].points == 21.0
