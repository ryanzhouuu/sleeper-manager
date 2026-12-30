"""Offers and searches use the rosters that trades in review will leave."""

import asyncio
from datetime import timedelta
from typing import Any

import pytest

from sleeper_manager.trades.finder_inputs import load_finder_inputs
from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.models import TradeRefusal, TradeSide
from sleeper_manager.trades.pending_trade import PendingTrade, pending_payload
from sleeper_manager.trades.team_totals import TradeInputs, roster_players
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources
from tests.sleeper_manager.trades.finder_support import FINDER, search
from tests.sleeper_manager.trades.support import request
from tests.sleeper_manager.trades.test_job import REQUEST, _run

ENTERED = NOW - timedelta(hours=1)
SIDES = (TradeSide(6, ("b",), ("x",)), TradeSide(3, ("x",), ("b",)))
PENDING = PendingTrade("t1", 11, 10, ENTERED, SIDES)
OFFER = {**REQUEST, "give": ["x"], "get": ["b"], "returns": {}}
SEARCH = {**FINDER, "give": ["x"], "protected": []}


def _with(payload: dict[str, Any], *trades: PendingTrade) -> dict[str, Any]:
    return {**payload, "pending": pending_payload(trades or (PENDING,))}


def _processed() -> FakeSources:
    """Sleeper after the trade: rosters moved, and the deal on record."""
    sources = FakeSources()
    sources.rosters[0]["players"] = ["a", "x", "c"]
    sources.rosters[1]["players"] = ["y", "b"]
    sources.transactions[10] = [
        {
            "transaction_id": "done",
            "type": "trade",
            "status": "complete",
            "leg": 10,
            "status_updated": int(NOW.timestamp() * 1000) - 1,
            "roster_ids": [6, 3],
            "adds": {"x": 6, "b": 3},
            "drops": {"x": 3, "b": 6},
        }
    ]
    return sources


def _load(sources: FakeSources, pending: tuple[PendingTrade, ...] = ()) -> TradeInputs:
    offer = request(give=("x",), get=("b",), pending=pending)
    return asyncio.run(load_inputs(offer, sources, now=NOW))


def test_an_offer_can_send_an_arriving_player() -> None:
    _, graded = _run(FakeSources(), _with(OFFER))
    _, refused = _run(FakeSources(), OFFER)

    assert graded["give"] == [{"id": "x", "name": "Jaren Jackson Jr."}]
    assert refused["error"]["code"] == "roster_changed"


def test_inputs_match_rosters_that_already_have_the_trade() -> None:
    before, after = _load(FakeSources(), (PENDING,)), _load(_processed())

    assert (before.mine, before.theirs) == (after.mine, after.theirs)
    assert before.free_agents == after.free_agents
    assert before.outlooks == after.outlooks
    assert before.market == after.market
    assert before.reserve_eligible == after.reserve_eligible
    assert before.warnings == after.warnings


def test_a_search_starts_from_the_new_rosters() -> None:
    wanted = search(give=["x"], pending=pending_payload((PENDING,)))

    inputs = asyncio.run(load_finder_inputs(wanted, FakeSources(), now=NOW))
    _, found = _run(FakeSources(), _with(SEARCH))

    assert set(roster_players(inputs.mine)) == {"a", "x", "c"}
    assert set(roster_players(inputs.opponents[3])) == {"y", "b"}
    assert "error" not in found
    assert _run(FakeSources(), _with({**SEARCH, "give": ["b"]}))[1]["error"]["code"] == (
        "roster_changed"
    )


def test_a_dropped_player_becomes_a_free_agent() -> None:
    sides = (TradeSide(6, ("a",), ("x",), ("b",)), TradeSide(3, ("x",), ("a",)))
    pending = PendingTrade("t1", 11, 10, ENTERED, sides)
    offer = request(give=("x",), get=("a",), pending=(pending,))

    assert "b" in asyncio.run(load_inputs(offer, FakeSources(), now=NOW)).free_agents


def test_a_trade_processed_while_waiting_is_applied_once() -> None:
    _, document = _run(_processed(), _with(OFFER))

    assert document["give"] == [{"id": "x", "name": "Jaren Jackson Jr."}]
    assert "pending" not in document
    assert _load(_processed(), (PENDING,)).mine == _load(_processed()).mine


def test_older_transactions_are_read_back_to_the_first_entry() -> None:
    sources = _processed()
    sources.transactions[7] = sources.transactions.pop(10)
    entry = PendingTrade("t1", 11, 8, ENTERED, SIDES)

    _, document = _run(sources, _with(OFFER, entry))

    assert "error" not in document


@pytest.mark.parametrize("payload", (OFFER, SEARCH))
def test_a_pending_trade_that_stopped_working_is_refused(payload: dict[str, Any]) -> None:
    sources = FakeSources()
    sources.rosters[0]["players"] = ["a", "c"]

    _, document = _run(sources, _with(payload))

    assert document["error"] == {
        "code": "roster_changed",
        "text": "Pending trades changed. Reload the rosters and try again.",
        "players": [],
    }


@pytest.mark.parametrize("payload", (OFFER, SEARCH))
def test_results_name_the_pending_trades_they_used(payload: dict[str, Any]) -> None:
    _, document = _run(FakeSources(), _with(payload))

    assert document["pending"] == [
        {
            "id": "t1",
            "week": 11,
            "sides": [
                {"roster_id": 6, "give": ["b"], "get": ["x"], "drops": []},
                {"roster_id": 3, "give": ["x"], "get": ["b"], "drops": []},
            ],
            "names": {"b": "Bench Guard", "x": "Jaren Jackson Jr."},
        }
    ]


def test_multi_team_results_name_them_too() -> None:
    sources = FakeSources()
    sources.rosters.append({"roster_id": 7, "players": ["f1"]})
    sides = [
        {"roster_id": 6, "give": ["x"], "get": ["f1"], "drops": []},
        {"roster_id": 3, "give": ["b"], "get": ["x"], "drops": []},
        {"roster_id": 7, "give": ["f1"], "get": ["b"], "drops": []},
    ]
    shared = {"schema": 1, "league_id": "L", "user_id": "U", "returns": {}, "start_week": 11}

    _, document = _run(sources, _with({**shared, "mode": "multi", "sides": sides}))

    assert [trade["id"] for trade in document["pending"]] == ["t1"]


@pytest.mark.parametrize("payload", (REQUEST, {**FINDER, "protected": []}))
def test_results_without_pending_trades_do_not_mention_them(payload: dict[str, Any]) -> None:
    assert "pending" not in _run(FakeSources(), payload)[1]


def test_a_broken_trade_refusal_is_not_reported_as_a_failed_source() -> None:
    sources = FakeSources()
    sources.rosters[0]["players"] = ["a", "c"]

    with pytest.raises(TradeRefusal) as refusal:
        _load(sources, (PENDING,))

    assert refusal.value.code == "roster_changed"
