"""Proofs of the Monday cutoff, fixed lock policy and prior-roster comparisons."""

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from sleeper_manager.backtesting.trade_ownership import markets
from sleeper_manager.backtesting.trade_role_history import archived_season, starter_scores
from sleeper_manager.backtesting.trade_roles import Case, league_report, replay, report
from sleeper_manager.trades.models import GameRow

START = date(2026, 10, 19)


def _game(player: str, week: int, day: int, score: float | None) -> GameRow:
    when = START + timedelta(weeks=week - 1, days=day)
    return GameRow(player, week, when, "den", score, 30.0 if score is not None else 0.0)


def _league(folder: Path) -> None:
    def save(name: str, data: object) -> None:
        (folder / f"{name}.json").write_text(json.dumps(data))

    league = {
        "league_id": "1",
        "season": "2026",
        "scoring_settings": {"pts": 1},
        "roster_positions": ["C"],
        "settings": {
            "leg": 2,
            "last_scored_leg": 2,
            "waiver_clear_days": 1,
            "waiver_after_game_start": 1,
            "waiver_day_of_week": 0,
            "daily_waivers": 0,
            "disable_adds": 0,
            "num_teams": 1,
        },
    }
    save("league", league)
    (folder / "ownership").mkdir()
    save("ownership/league", league)
    save("ownership/rosters", [{"roster_id": 1, "league_id": "1", "players": [], "reserve": ["a"]}])
    for leg in range(3):
        save(f"ownership/transactions-{leg}", [])
    save("players", {p: {"fantasy_positions": ["C"]} for p in ("a", "b")})
    for week, starter in enumerate(("a", "b"), 1):
        rows = [
            {
                "week": week,
                "date": _game(p, week, 0, score).played_on.isoformat(),
                "player_id": p,
                "team": "DEN",
                "stats": {"pts": score, "min": 30},
            }
            for p, score in (("a", 40), ("b", 20), ("TEAM_DEN", 240))
        ]
        save(f"stats-{week}", rows)
        save(
            f"matchups-{week}",
            [
                {
                    "roster_id": 1,
                    "players": ["b"],
                    "points": 0,
                    "starters": [starter, "0"],
                    "starters_points": [0, 0],
                }
            ],
        )
    save("forecast-2", {"persisted_at": "2026-10-26T01:00:00+00:00", "players": {"b": {"pts": 21}}})


def test_prior_ownership_excludes_team_totals_and_real_starter_zero_counts(tmp_path: Path) -> None:
    _league(tmp_path)
    weekly = league_report(tmp_path, 2)["league_1w"]
    assert weekly["lock"]["n"] == 2
    assert weekly["free_agent_pool"]["n"] == 1
    assert weekly["top_free_agent"]["baseline_actual"] == 20
    assert weekly["actual_starters"]["available"] == 1
    assert weekly["actual_starters"]["roles_mae"] > 15
    assert starter_scores(tmp_path, [2]) == {(2, "b"): 0}


def test_late_forecast_and_bad_starter_totals_fail_closed(tmp_path: Path) -> None:
    _league(tmp_path)
    (tmp_path / "forecast-2.json").write_text(
        json.dumps({"persisted_at": "2026-10-26T04:00:00+00:00", "players": {}})
    )
    with pytest.raises(ValueError, match="before Monday"):
        archived_season(tmp_path, [1, 2])
    path = tmp_path / "matchups-2.json"
    team = json.loads(path.read_text())[0]
    path.write_text(json.dumps([{**team, "points": 22}]))
    with pytest.raises(ValueError, match="team total"):
        starter_scores(tmp_path, [2])


def test_future_minutes_scores_and_teammate_status_cannot_change_a_forecast() -> None:
    rows = [replace(_game("a", 1, d, 20), minutes=12 if d < 3 else 30) for d in range(6)] + [
        _game("b", 1, d, 25 if d < 3 else None) for d in range(6)
    ]

    def predict(later: float) -> Case:
        future = [replace(_game("a", 2, 0, later), minutes=later), _game("b", 2, 0, later or None)]
        return next(c for key, c in replay(rows + future) if key == "lock" and c.player == "a")

    low, high = predict(0), predict(30)
    assert low.linked and low.roles != low.minutes
    assert low == replace(high, actual=0)


def test_lock_threshold_cannot_take_a_later_better_score_and_dnp_counts_as_zero() -> None:
    rows = [
        _game("a", 1, 0, 20),
        _game("a", 2, 0, 30),
        _game("a", 2, 2, 50),
        _game("a", 3, 0, None),
    ]
    results = list(replay(rows))
    assert [case.actual for kind, case in results if kind == "lock"] == [30, 0]
    assert [case.actual for kind, case in results if kind == "game"] == [30, 50]
    assert [case.actual for _, case in replay(rows, horizon=2)] == [15]


def test_duplicate_games_and_bad_calendar_are_rejected() -> None:
    row = _game("a", 1, 0, 15)
    with pytest.raises(ValueError, match="Duplicate"):
        list(replay([row, row]))
    with pytest.raises(ValueError, match="Monday"):
        list(replay([row, replace(row, played_on=START + timedelta(days=8))]))


def test_report_measures_paired_error_and_separates_changes_to_the_pick() -> None:
    first = Case(2, "unrostered", True, 20, 30, 28, 25, player="a")
    other = replace(first, player="b", actual=35, roles=34)
    summary = report([("lock", first), ("pick_baseline", first), ("pick_roles", other)])
    assert summary["lock"]["gain_pct"] == 50
    assert summary["top_free_agent"]["changed"] == 1
    assert summary["top_free_agent"]["roles_mae"] == 1


def test_sunday_game_lock_uses_prior_team_until_overnight_processing(tmp_path: Path) -> None:
    _league(tmp_path)
    history = archived_season(tmp_path, [1, 2])
    sunday = _game("b", 1, 6, None)
    history = replace(history, games=(*history.games, (sunday, {})))
    assert markets(tmp_path, history, hour=0)[2].blocked == {"b"}
    assert markets(tmp_path, history)[2].blocked == frozenset()
