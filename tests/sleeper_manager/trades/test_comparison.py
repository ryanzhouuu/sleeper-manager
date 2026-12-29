"""Trade verdicts on leagues small enough to check by hand."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.models import TeamRoster, TradeRequest
from sleeper_manager.trades.outlook import OutlookSettings
from tests.sleeper_manager.trades.support import CERTAIN, PLAYOFFS_BEGIN, inputs, request

NOW = datetime(2026, 12, 22, 18, tzinfo=UTC)
NOISY = replace(CERTAIN, level_error_sd=1.5)


def _compare(
    trade_inputs: object, settings: OutlookSettings = CERTAIN, trade: TradeRequest | None = None
) -> dict[str, Any]:
    return compare(trade or request(), trade_inputs, settings=settings, computed_at=NOW)  # type: ignore[arg-type]


def _period(document: dict[str, Any], key: str) -> dict[str, float]:
    (period,) = [item for item in document["periods"] if item["key"] == key]
    return period


def test_identical_players_change_nothing() -> None:
    certain = _compare(inputs({"a": 30.0, "x": 30.0}))
    noisy = _compare(inputs({"a": 30.0, "x": 30.0}), NOISY)

    assert [period["change"] for period in certain["periods"]] == [0, 0, 0, 0]
    assert certain["verdict"]["code"] == noisy["verdict"]["code"] == "close"
    assert certain["flips"] == []


def test_better_player_helps_and_worse_player_hurts() -> None:
    helps = _compare(inputs({"a": 30.0, "x": 40.0}), NOISY)
    hurts = _compare(inputs({"a": 40.0, "x": 30.0}), NOISY)

    assert helps["verdict"]["code"] == "helps"
    assert hurts["verdict"]["code"] == "hurts"
    assert _period(helps, "all")["change"] == pytest.approx(10, abs=0.7)
    assert _period(helps, "all")["low"] > 0
    assert helps["their_change"]["change"] == pytest.approx(-10, abs=0.7)


def test_verdict_names_a_team_that_is_not_the_owners() -> None:
    league = inputs({"a": 30.0, "x": 40.0})

    assert _compare(league)["verdict"]["text"].startswith("Your team projects")
    chosen = _compare(league, trade=request(my_roster_id=6))
    assert chosen["verdict"]["text"].startswith("Mine projects")


def test_reversed_trade_reverses_the_change() -> None:
    forward = _compare(inputs({"a": 30.0, "x": 40.0}))
    backward = _compare(
        inputs({"a": 30.0, "x": 40.0}, mine=("x",), theirs=("a",)),
        trade=request(give=("x",), get=("a",)),
    )

    for key in ("next_two", "regular", "playoffs", "all"):
        assert _period(backward, key)["change"] == -_period(forward, key)["change"]


def test_sources_that_disagree_make_it_depend_on_the_estimates() -> None:
    document = _compare(inputs({"a": 30.0, "x": 40.0}, season={"x": 20.0}), NOISY)

    assert document["verdict"]["code"] == "depends"
    changes = {item["key"]: item["change"] for item in document["estimates"]}
    assert changes["blend"] > 0 > changes["season"]


def test_opposite_periods_are_a_tradeoff_even_when_the_total_is_unclear() -> None:
    document = _compare(
        inputs(
            {"a": 30.0, "b": 25.0, "x": 48.0},
            mine=("a", "b"),
            theirs=("x",),
            returns={"x": PLAYOFFS_BEGIN},
        ),
        NOISY,
    )

    total = _period(document, "all")
    assert total["low"] < 0 < total["high"]
    assert _period(document, "regular")["high"] < 0 < _period(document, "playoffs")["low"]
    assert document["verdict"]["code"] == "tradeoff"


def test_periods_average_their_own_weeks() -> None:
    document = _compare(
        inputs({"a": 30.0, "x": 44.0}, returns={"x": PLAYOFFS_BEGIN}),
        replace(CERTAIN, team_scale=0.5),
    )

    assert _period(document, "regular") == {
        "key": "regular",
        "now": 15.0,
        "after": 0.0,
        "change": -15.0,
        "low": -15.0,
        "high": -15.0,
    }
    assert _period(document, "playoffs")["change"] == 7.0
    assert _period(document, "all")["change"] == pytest.approx((-15 * 11 + 7 * 3) / 14, abs=0.05)


def test_same_request_reproduces_the_document() -> None:
    settings = replace(NOISY, absence_start=0.1, absence_end=0.4)
    first = _compare(inputs({"a": 30.0, "x": 33.0}), settings)

    assert _compare(inputs({"a": 30.0, "x": 33.0}), settings) == first
    assert json.loads(json.dumps(first)) == first


def test_flip_reports_the_games_share_that_reverses_a_trade() -> None:
    document = _compare(inputs({"a": 30.0, "x": 50.0}))

    (flip,) = document["flips"]
    assert (flip["player"], flip["kind"]) == ("Player x", "games")
    assert flip["threshold"] == pytest.approx(0.6, abs=0.05)
    assert "60%" in flip["text"]


def test_flip_reports_the_nearer_level_change() -> None:
    document = _compare(inputs({"a": 30.0, "x": 33.0}))

    (flip,) = document["flips"]
    assert flip["kind"] == "level"
    assert abs(flip["threshold"] - 1) == pytest.approx(0.1, abs=0.02)


def test_lopsided_trade_reports_no_plausible_flip() -> None:
    document = _compare(
        inputs({"a": 30.0, "x": 50.0, "y": 45.0}, theirs=("x", "y")),
        trade=request(get=("x", "y")),
    )

    assert document["verdict"]["code"] == "helps"
    assert document["flips"] == []


def test_uneven_trade_lists_drops_and_pickups_by_name() -> None:
    trade_inputs = inputs(
        {"a": 30.0, "b": 10.0, "x": 40.0, "z": 20.0, "f": 12.0},
        mine=("a", "b"),
        theirs=("x", "z"),
    )

    document = _compare(replace(trade_inputs, free_agents=("f",)), trade=request(get=("x", "z")))

    assert document["changes"]["mine"] == {
        "dropped": [{"id": "b", "name": "Player b"}],
        "added": [],
        "reserve": {"count": 0, "options": []},
    }
    assert document["changes"]["theirs"]["added"] == [{"id": "f", "name": "Player f"}]


def test_open_reserve_spot_is_offered_to_every_injured_player_by_name() -> None:
    levels = {"a": 30.0, "b": 10.0, "c": 5.0, "r": 20.0, "x": 40.0}
    base = inputs(levels, mine=("a", "b", "c"))
    trade_inputs = replace(
        base,
        mine=replace(base.mine, reserve=("r",)),
        reserve_eligible=frozenset({"b", "c", "r"}),
    )

    document = _compare(trade_inputs, trade=request(give=("r",)))

    assert document["changes"]["mine"] == {
        "dropped": [],
        "added": [],
        "reserve": {
            "count": 1,
            "options": [{"id": "b", "name": "Player b"}, {"id": "c", "name": "Player c"}],
        },
    }


def test_return_dates_are_listed_as_assumptions() -> None:
    document = _compare(
        inputs({"a": 30.0, "x": 44.0}, returns={"x": PLAYOFFS_BEGIN}, warnings=("Note",))
    )

    assert document["assumptions"] == [
        {"id": "x", "name": "Player x", "returns_on": "2027-03-15", "source": "espn"}
    ]
    assert document["warnings"] == ["Note"]


def test_reserve_player_counts_once_he_returns() -> None:
    trade_inputs = replace(
        inputs({"a": 30.0, "r": 50.0, "x": 30.0}, returns={"r": PLAYOFFS_BEGIN}),
        mine=TeamRoster(6, "Mine", ("a",), ("r",)),
    )

    document = _compare(trade_inputs)

    assert _period(document, "regular")["now"] == 30.0
    assert _period(document, "playoffs")["now"] == 50.0


@pytest.mark.parametrize("delta", [1.0, -1.0])
def test_close_offer_reports_direction_and_counts_improvements(delta: float) -> None:
    result = _compare(inputs({"a": 30.0, "x": 30.0 + delta}), NOISY)
    period = _period(result, "all")
    assert period["low"] < 0 < period["high"]
    assert result["verdict"]["code"] == "close"
    assert ("more" if delta > 0 else "fewer") in result["verdict"]["text"]
    assert str(abs(period["change"])) in result["verdict"]["text"]
    counts = result["simulations"]
    assert counts["total"] == 200
    assert 0 < counts["improved"] < counts["total"]
    assert (counts["improved"] > 100) == (delta > 0)
    assert counts["unchanged"] == 0


def test_counts_paired_seasons_not_individual_weeks_or_ties() -> None:
    mixed = _compare(inputs({"a": 30.0, "x": 44.0}, returns={"x": PLAYOFFS_BEGIN}))
    tied = _compare(inputs({"a": 30.0, "x": 30.0}))
    better = _compare(inputs({"a": 30.0, "x": 31.0}))

    assert mixed["simulations"] == {"total": 200, "improved": 0, "unchanged": 0}
    assert tied["simulations"] == {"total": 200, "improved": 0, "unchanged": 200}
    assert "no change" in tied["verdict"]["text"].lower()
    assert better["simulations"] == {"total": 200, "improved": 200, "unchanged": 0}


def test_values_share_the_pickup_pool_before_an_uneven_trade() -> None:
    league = inputs(
        {"a": 30.0, "b": 15.0, "x": 42.0, "f": 20.0, "g": 41.0},
        mine=("a", "b"),
        returns={"g": PLAYOFFS_BEGIN},
    )
    result = _compare(replace(league, free_agents=("g", "f")), trade=request(give=("a", "b")))

    assert result["changes"]["mine"]["added"][0]["id"] == "f"
    assert result["player_values"] == {
        "replacement": {"id": "f", "name": "Player f", "weekly_points": 20.0},
        "weekly_points": {"a": 30.0, "b": 15.0, "x": 42.0},
        "trade_values": {"a": 0.0, "b": 0.0, "x": 40.0},
    }
    assert _period(result, "all")["change"] == 12.0


def test_a_player_who_helps_less_than_the_best_free_agent_is_worth_zero() -> None:
    league = inputs({"a": 30.0, "x": 42.0, "f": 35.0, "z": 20.0})
    market = replace(league.market, teams=(("a",), ("x",), ("z",)))
    result = _compare(replace(league, free_agents=("f",), market=market))

    assert result["player_values"]["trade_values"]["a"] == 0.0


def test_no_replacement_still_reports_weekly_scores_including_missed_weeks() -> None:
    result = _compare(inputs({"a": 30.0, "x": 42.0}, returns={"x": PLAYOFFS_BEGIN}))

    assert result["player_values"] == {
        "replacement": None,
        "weekly_points": {"a": 30.0, "x": 9.0},
        "trade_values": {"a": None, "x": None},
    }


def test_scaled_values_weight_playoff_opportunities_and_include_outside_teams() -> None:
    """Only the playoff weeks let x beat the starter on either other team."""
    league = inputs({"a": 30.0, "x": 50.0, "f": 20.0, "z": 40.0}, returns={"x": PLAYOFFS_BEGIN})
    market = replace(league.market, teams=(("a",), ("x",), ("z",)))
    result = _compare(replace(league, free_agents=("f",), market=market))
    expected = (20 + 10) / 2 * 3.3 / 14.3 * 100 / 30
    assert result["player_values"]["trade_values"]["x"] == round(expected, 1)
