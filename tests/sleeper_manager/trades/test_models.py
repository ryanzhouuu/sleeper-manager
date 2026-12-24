"""Weekly Sleeper rows become scored or missed games under this league's rules."""

from datetime import date

import pytest

from sleeper_manager.domain.scoring import BoxScoreLine, ScoringPolicy, calculate_fantasy_points
from sleeper_manager.trades.models import (
    TradeRefusal,
    game_row,
    parse_trade_request,
    trade_payload,
)
from tests.sleeper_manager.trades.support import request

POLICY = ScoringPolicy(
    points=0.5,
    rebounds=1,
    assists=1,
    steals=2,
    blocks=2,
    turnovers=-1,
    three_pointers_made=0.5,
    double_double=1,
    triple_double=2,
)


def _row(stats: dict[str, float], **changes: object) -> dict[str, object]:
    return {
        "player_id": "1511",
        "week": 8,
        "date": "2026-12-07",
        "team": "GS",
        "stats": stats,
        **changes,
    }


def test_game_row_scores_with_league_policy() -> None:
    stats = {
        "min": 34.2,
        "pts": 27.0,
        "reb": 13.0,
        "ast": 10.0,
        "stl": 1.0,
        "blk": 1.0,
        "to": 3.0,
        "tpm": 2.0,
    }

    row = game_row(_row(stats), POLICY)

    line = BoxScoreLine(27, 13, 10, 1, 1, 3, 2)
    assert row.points == calculate_fantasy_points(line, POLICY) == 41.5
    assert (row.player_id, row.week, row.played_on) == ("1511", 8, date(2026, 12, 7))
    assert row.team == "gsw"


@pytest.mark.parametrize("stats", ({}, {"min": 0.0}, {"pts": 0.0}))
def test_game_row_without_minutes_is_a_missed_game(stats: dict[str, float]) -> None:
    assert game_row(_row(stats), POLICY).points is None


@pytest.mark.parametrize("change", ({"date": None}, {"player_id": None}, {"week": "x"}))
def test_malformed_game_row_is_rejected(change: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Sleeper game row"):
        game_row(_row({}, **change), POLICY)


@pytest.mark.parametrize("team", (None, 4))
def test_request_round_trips_with_or_without_a_chosen_team(team: int | None) -> None:
    trade = request(my_roster_id=team)

    payload = trade_payload(trade)

    assert ("my_roster_id" in payload) == (team is not None)
    assert parse_trade_request(payload) == trade


@pytest.mark.parametrize("team", (3, "4"))
def test_unusable_chosen_team_is_refused(team: object) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        parse_trade_request({**trade_payload(request()), "my_roster_id": team})

    assert refusal.value.code == "invalid_request"


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "12"])
def test_unusable_minutes_are_rejected(value: float) -> None:
    with pytest.raises(ValueError, match="minutes"):
        game_row(_row({"min": value}), POLICY)
