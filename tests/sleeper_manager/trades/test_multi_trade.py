"""One simultaneous offer is graded with paired simulations for every participant."""

from dataclasses import replace

import pytest

from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.models import (
    MultiTradeRequest,
    TeamRoster,
    TradeSide,
    parse_trade_request,
    trade_payload,
)
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources
from tests.sleeper_manager.trades.support import CERTAIN, inputs
from tests.sleeper_manager.trades.test_job import _run

OFFER = MultiTradeRequest(
    "L",
    "U",
    (
        TradeSide(6, ("a",), ("x",)),
        TradeSide(3, ("x",), ("f1",)),
        TradeSide(7, ("f1",), ("a",)),
    ),
    {},
    11,
)


def sources() -> FakeSources:
    league = FakeSources()
    league.rosters.append({"roster_id": 7, "players": ["f1"]})
    return league


def test_job_prices_and_grades_all_rosters_in_one_pass() -> None:
    payload = trade_payload(OFFER)
    assert parse_trade_request(payload) == OFFER
    league = sources()
    code, result = _run(league, payload)
    assert code == 0
    assert [g["roster_id"] for g in result["grades"]] == [6, 3, 7]
    assert [g["get"][0]["id"] for g in result["grades"]] == ["x", "f1", "a"]
    assert all(g["simulations"]["total"] == 200 for g in result["grades"])
    assert set(result["player_values"]["weekly_points"]) == {"a", "x", "f1"}
    assert any("roster ID" in w for w in result["warnings"])
    assert sum(url.endswith("/rosters") for url in league.urls) == 1
    for roster in league.rosters:
        roster["settings"] = {"waiver_position": roster["roster_id"]}
    reversed_offer = replace(OFFER, sides=OFFER.sides[::-1])
    _, reordered = _run(league, trade_payload(reversed_offer))
    assert reordered["grades"][::-1] == result["grades"]
    assert any("Sleeper waiver" in w for w in reordered["warnings"])


def test_four_team_cycle_uses_each_lineup_and_each_estimate() -> None:
    offer = replace(
        OFFER, sides=(*OFFER.sides[:2], TradeSide(7, ("f1",), ("z",)), TradeSide(8, ("z",), ("a",)))
    )
    league = replace(
        inputs(
            {"a": 10, "x": 20, "f1": 40, "z": 30, "star": 50}, season={"f1": 15}, mine=("a", "star")
        ),
        additional=(TeamRoster(7, "Seven", ("f1",), ()), TeamRoster(8, "Eight", ("z",), ())),
        priority=(6, 3, 7, 8),
    )
    result = compare(offer, league, settings=CERTAIN, computed_at=NOW)
    grades = list(result["grades"])  # type: ignore[call-overload]
    assert [g["periods"][-1]["change"] for g in grades] == [0, 20, -10, -20]
    assert [g["verdict"]["code"] for g in grades] == ["close", "depends", "depends", "hurts"]
    assert grades[0]["simulations"]["unchanged"] == 200
    assert grades[1]["simulations"]["improved"] == 200


@pytest.mark.parametrize("missing", ["gone", "unpriced", "team"])
def test_third_roster_is_checked_before_grading(missing: str) -> None:
    league = sources()
    if missing == "gone":
        league.rosters[-1]["players"] = []
    elif missing == "team":
        league.rosters.pop()
    else:
        league.rosters[-1]["players"] = ["y"]
        league.rosters[1]["players"] = ["x"]
    offer = trade_payload(OFFER)
    if missing == "unpriced":
        offer = trade_payload(
            replace(
                OFFER,
                sides=(OFFER.sides[0], TradeSide(3, ("x",), ("y",)), TradeSide(7, ("y",), ("a",))),
            )
        )
    _, result = _run(league, offer)
    assert (
        result["error"]["code"]
        == {"gone": "roster_changed", "team": "invalid_request", "unpriced": "missing_estimate"}[
            missing
        ]
    )
    assert "grades" not in result
