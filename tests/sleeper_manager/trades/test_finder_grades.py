"""Both teams' full grades come from the exact simulations a manual offer runs."""

import json
from dataclasses import replace
from typing import Any

import pytest

from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.grading import grade_pair, weekly_by_source
from sleeper_manager.trades.models import TeamRoster, TradeRequest
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, OutlookSettings
from sleeper_manager.trades.team_totals import TradeInputs
from tests.sleeper_manager.trades.fake_sources import NOW
from tests.sleeper_manager.trades.support import CERTAIN, PLAYOFFS_BEGIN, inputs, request


def _league() -> TradeInputs:
    """Uneven packages here force drops, pickups and a reserve move."""
    league = inputs(
        {"a": 30.0, "b": 22.0, "c": 18.0, "x": 40.0, "y": 12.0, "z": 26.0, "f1": 15.0, "f2": 9.0},
        season={"x": 25.0, "f1": 19.0},
        theirs=("x", "y", "z"),
        slots=("PG", "UTIL"),
        returns={"x": PLAYOFFS_BEGIN},
    )
    return replace(
        league,
        mine=TeamRoster(6, "Mine", ("a", "b"), ("c",)),
        free_agents=("f1", "f2"),
        reserve_eligible=frozenset({"c"}),
    )


def _overall(grade: dict[str, Any]) -> dict[str, float]:
    period = next(p for p in grade["periods"] if p["key"] == "all")
    return {key: period[key] for key in ("change", "low", "high")}


def test_pair_matches_a_manual_offer() -> None:
    trade, data = request(), inputs({"a": 30.0, "x": 40.0})
    manual = compare(trade, data, settings=CERTAIN, computed_at=NOW)

    mine, theirs = grade_pair(trade, data, settings=CERTAIN, computed_at=NOW)

    assert mine["periods"] == manual["periods"]
    assert mine["verdict"] == manual["verdict"]
    assert _overall(theirs) == manual["their_change"]
    assert theirs["verdict"]["code"] == "hurts"


@pytest.mark.parametrize("settings", [CERTAIN, DEFAULT_SETTINGS])
@pytest.mark.parametrize(
    "trade",
    [
        request(),
        request(my_roster_id=6),
        request(give=("a", "b"), get=("x",)),
        request(give=("c",), get=("x", "z")),
        request(give=("a",), get=("x", "y")),
    ],
)
def test_pair_matches_manual_offers_that_force_roster_moves(
    trade: TradeRequest, settings: OutlookSettings
) -> None:
    data = _league()
    manual: dict[str, Any] = compare(trade, data, settings=settings, computed_at=NOW)

    mine, theirs = grade_pair(trade, data, settings=settings, computed_at=NOW)

    for key in ("periods", "verdict", "estimates", "simulations", "give", "get"):
        assert mine[key] == manual[key]
    assert (mine["changes"], theirs["changes"]) == (
        manual["changes"]["mine"],
        manual["changes"]["theirs"],
    )
    assert _overall(theirs) == manual["their_change"]
    assert (theirs["give"], theirs["get"]) == (manual["get"], manual["give"])
    assert mine["simulations"]["total"] == theirs["simulations"]["total"] == 200
    assert json.loads(json.dumps([mine, theirs])) == [mine, theirs]


def test_grades_have_the_fields_of_a_multi_team_grade() -> None:
    mine, theirs = grade_pair(request(), _league(), settings=CERTAIN, computed_at=NOW)

    assert (mine["roster_id"], mine["name"]) == (6, "Mine")
    assert (theirs["roster_id"], theirs["name"]) == (3, "Theirs")
    assert (
        set(mine)
        == set(theirs)
        == {
            "roster_id",
            "name",
            "give",
            "get",
            "changes",
            "simulations",
            "periods",
            "verdict",
            "estimates",
        }
    )


def test_opponent_can_see_estimates_disagree() -> None:
    data = inputs({"a": 30.0, "x": 20.0}, season={"a": 10.0})

    _, theirs = grade_pair(request(), data, settings=CERTAIN, computed_at=NOW)

    assert theirs["verdict"]["code"] == "depends"


def test_precomputed_weeks_change_nothing() -> None:
    data = _league()

    reused = grade_pair(
        request(), data, settings=CERTAIN, computed_at=NOW, weekly=weekly_by_source(data)
    )

    assert reused == grade_pair(request(), data, settings=CERTAIN, computed_at=NOW)
