"""One player's season becomes readable rows scored under this league's rules."""

from datetime import date

import pytest

from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.trades.game_log import game_log

POLICY = ScoringPolicy(points=0.5, rebounds=1, assists=1, turnovers=-1)
TODAY = date(2026, 12, 22)
LINE = {"min": 34.6, "pts": 27.0, "reb": 13.0, "ast": 10.0, "to": 3.0, "tpm": 2.0}


def _row(week: int, day: str, stats: dict[str, float], **changes: object) -> dict[str, object]:
    return {
        "player_id": "1511",
        "week": week,
        "date": day,
        "team": "GS",
        "opponent": "BOS",
        "is_away_team": True,
        "stats": stats,
        **changes,
    }


def test_a_played_game_lists_its_score_and_every_stat() -> None:
    (game,) = game_log({"8": [_row(8, "2026-12-07", LINE)], "9": []}, POLICY, TODAY)

    assert game == {
        "date": "2026-12-07",
        "week": 8,
        "opponent": "BOS",
        "away": True,
        "played": {
            "fantasy": 33.5,
            "min": 35,
            "pts": 27,
            "reb": 13,
            "ast": 10,
            "stl": 0,
            "blk": 0,
            "to": 3,
            "tpm": 2,
        },
    }


def test_games_run_newest_first_across_weeks() -> None:
    weeks = {
        "10": [_row(10, "2026-12-21", LINE)],
        "2": [_row(2, "2026-10-28", LINE), _row(2, "2026-10-30", LINE)],
    }

    days = [game["date"] for game in game_log(weeks, POLICY, TODAY)]

    assert days == ["2026-12-21", "2026-10-30", "2026-10-28"]


def test_a_past_game_without_minutes_was_missed() -> None:
    (game,) = game_log({"9": [_row(9, "2026-12-15", {})]}, POLICY, TODAY)

    assert game["played"] is None


def test_a_game_without_minutes_today_may_not_have_started() -> None:
    assert game_log({"10": [_row(10, "2026-12-22", {})]}, POLICY, TODAY) == []


@pytest.mark.parametrize(
    "weeks",
    (
        {"9": None},
        {"9": ["row"]},
        {"9": [_row(9, "2026-12-15", LINE, opponent=None)]},
        {"9": [_row(9, "2026-12-15", LINE, is_away_team=None)]},
    ),
)
def test_unusable_rows_are_rejected(weeks: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        game_log(weeks, POLICY, TODAY)
