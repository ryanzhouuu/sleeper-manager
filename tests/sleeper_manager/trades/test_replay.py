"""Real transactions supply past membership while the simulation uses current forecasts."""

import asyncio
from dataclasses import replace

import pytest

from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.models import Replay, TradeRefusal, parse_trade_request, trade_payload
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources
from tests.sleeper_manager.trades.support import request

TRADE = {
    "transaction_id": "T",
    "leg": 8,
    "status_updated": 100,
    "status": "complete",
    "type": "trade",
    "roster_ids": [3, 6],
    "adds": {"a": 6, "x": 3},
    "drops": {"x": 6, "a": 3},
}
REPLAY = request(their_roster_id=6, replay=Replay("T", 8, 3))


def test_replay_restores_players_and_free_agents_before_trade() -> None:
    sources = FakeSources()
    sources.transactions[8] = [
        {**TRADE, "transaction_id": "earlier", "status_updated": 99},
        TRADE,
    ]
    sources.transactions[10] = [
        {
            **TRADE,
            "type": "waiver",
            "transaction_id": "later",
            "status_updated": 200,
            "leg": 10,
            "adds": {"y": 3},
            "drops": {"f1": 3},
        }
    ]
    trade = parse_trade_request(trade_payload(REPLAY))
    inputs = asyncio.run(load_inputs(trade, sources, now=NOW))

    assert trade == REPLAY
    assert inputs.mine.roster_id == 3 and inputs.mine.active == ("a", "f1")
    assert inputs.theirs.active == ("b", "c", "x")
    assert inputs.free_agents == ("f2",)
    assert inputs.weeks[0] == 11
    result = compare(trade, inputs, settings=DEFAULT_SETTINGS, computed_at=NOW)
    assert result["me"] == {"roster_id": 3, "name": "them"}
    assert result["give"] == [{"id": "a", "name": "Luka Dončić"}]


def test_multi_team_replay_uses_each_teams_actual_package() -> None:
    sources = FakeSources()
    sources.rosters.append({"roster_id": 9, "players": ["f1"]})
    sources.transactions[8] = [
        {
            **TRADE,
            "roster_ids": [3, 6, 9],
            "adds": {"a": 6, "x": 3, "f1": 9},
            "drops": {"x": 9, "a": 3, "f1": 6},
        }
    ]
    inputs = asyncio.run(load_inputs(REPLAY, sources, now=NOW))
    assert [s.get for s in inputs.packages] == [("x",), ("a",), ("f1",)]
    assert "x" not in inputs.theirs.active
    result = compare(REPLAY, inputs, settings=DEFAULT_SETTINGS, computed_at=NOW)
    assert result["get"] == [{"id": "x", "name": "Jaren Jackson Jr."}]


def test_one_sided_transfer_supports_estimated_reserve_and_overflow() -> None:
    sources = FakeSources()
    sources.catalog["b"]["injury_status"] = "Out"
    sources.rosters[0]["players"].append("f1")
    sources.transactions[8] = [{**TRADE, "adds": {"x": 3}, "drops": {"x": 6}}]
    trade = parse_trade_request(trade_payload(replace(REPLAY, give=())))
    inputs = asyncio.run(load_inputs(trade, sources, now=NOW))
    assert inputs.theirs.reserve == ("b",)
    assert len(inputs.theirs.active) == 4
    assert any("over today's roster limit" in w for w in inputs.warnings)
    result = compare(trade, inputs, settings=DEFAULT_SETTINGS, computed_at=NOW)
    assert result["give"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"give": ("f2",)},
        {"replay": Replay("T", 8, 12)},
        {"replay": Replay("missing", 8, 3)},
        {"their_roster_id": 3},
    ],
)
def test_replay_refuses_unverified_package_or_participant(change: dict[str, object]) -> None:
    sources = FakeSources()
    sources.transactions[8] = [TRADE]
    with pytest.raises(TradeRefusal, match="does not match"):
        asyncio.run(load_inputs(replace(REPLAY, **change), sources, now=NOW))


def test_conflicting_ownership_cannot_produce_a_projection() -> None:
    sources = FakeSources()
    sources.transactions[8] = [TRADE]
    sources.rosters[0]["players"].remove("a")
    with pytest.raises(TradeRefusal, match="disagree"):
        asyncio.run(load_inputs(REPLAY, sources, now=NOW))
