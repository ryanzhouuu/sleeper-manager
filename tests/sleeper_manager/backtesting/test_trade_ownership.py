"""Trades, reserve lists and waivers do not follow matchup participation."""

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from sleeper_manager.backtesting.trade_archive import capture
from sleeper_manager.backtesting.trade_ownership import _read_moves, reconstruct
from sleeper_manager.integrations.sleeper.client import SleeperClient
from sleeper_manager.trades.waivers import Move
from sleeper_manager.trades.weeks import FANTASY_ZONE

MONDAY = datetime(2026, 11, 2, 4, tzinfo=FANTASY_ZONE)
STAMP = int(MONDAY.timestamp() * 1000)
HOUR = 3_600_000


def test_two_trades_and_later_release_do_not_create_a_free_agent_gap() -> None:
    events = [
        Move(STAMP - 90 * HOUR, "trade", {"p": 2}, {"p": 1}),
        Move(STAMP - 10 * HOUR, "trade", {"p": 3}, {"p": 2}),
        Move(STAMP + 1, "free_agent", {"q": 3}, {"p": 3}),
    ]

    def at(hours: int):
        return reconstruct({"q": 3}, [1, 2, 3], events, MONDAY + timedelta(hours=hours), 1)

    assert at(-100).teams == (("p",), (), ())
    assert at(-20).teams == ((), ("p",), ())
    assert at(0).teams == ((), (), ("p",))
    assert not at(0).blocked
    assert at(1).blocked == {"p"}
    with pytest.raises(ValueError, match="Acquisition"):
        reconstruct({"q": 1}, [1, 2, 3], events, MONDAY, 1)


def test_overnight_claim_enters_roster_only_after_processing() -> None:
    claim = Move(STAMP - HOUR, "waiver", {"new": 1}, {"old": 1})
    before = reconstruct(
        {"new": 1}, [1], [claim], MONDAY - timedelta(hours=4), 1, frozenset({"new"})
    )
    assert before.teams == (("old",),) and before.blocked == {"new"}
    after = reconstruct({"new": 1}, [1], [claim], MONDAY, 1)
    assert after.teams == (("new",),) and after.blocked == {"old"}


def test_clearance_boundaries_and_quick_free_agent_exception() -> None:
    events = [
        Move(STAMP - 48 * HOUR, "free_agent", {}, {"cleared": 1}),
        Move(STAMP - 25 * HOUR, "free_agent", {"held": 1}, {}),
        Move(STAMP - 24 * HOUR, "free_agent", {}, {"yesterday": 1}),
        Move(STAMP - 2 * HOUR, "waiver", {"claim": 1}, {}),
        Move(STAMP - 2 * HOUR, "free_agent", {"quick": 1}, {}),
        Move(STAMP - HOUR, "free_agent", {}, {"held": 1, "claim": 1, "quick": 1}),
    ]
    assert reconstruct({}, [1], events, MONDAY, 1).blocked == {"held", "claim"}
    assert reconstruct({}, [1], events, MONDAY, 2).blocked == {"held", "claim", "yesterday"}
    assert not reconstruct({}, [1], events, MONDAY, 0).blocked


def test_moving_clocks_do_not_extend_a_one_day_hold() -> None:
    sunday = datetime(2026, 11, 1, 1, 30, tzinfo=FANTASY_ZONE)
    event = Move(int(sunday.timestamp() * 1000), "free_agent", {}, {"a": 1})
    midnight = MONDAY.replace(hour=0)
    assert reconstruct({}, [1], [event], midnight, 1).blocked == {"a"}
    assert not reconstruct({}, [1], [event], MONDAY, 1).blocked


def test_archive_rejects_gaps_and_conflicts(tmp_path: Path) -> None:
    move = dict(
        status="complete",
        type="free_agent",
        transaction_id="t",
        leg=1,
        status_updated=STAMP,
        adds={"p": 1},
        drops=None,
    )
    path = tmp_path / "transactions-1.json"
    path.write_text(json.dumps([move, move, {"status": "failed"}]))
    with pytest.raises(FileNotFoundError):
        _read_moves(tmp_path, 1, {1})
    (tmp_path / "transactions-0.json").write_text("[]")
    assert len(_read_moves(tmp_path, 1, {1})) == 1
    path.write_text(json.dumps([move, {**move, "adds": None}]))
    with pytest.raises(ValueError, match="Conflicting"):
        _read_moves(tmp_path, 1, {1})


def test_capture_refuses_racing_roster_and_excludes_manager_data(tmp_path: Path) -> None:
    league = {"league_id": "1", "season": "2026", "settings": {"leg": 1}}
    (tmp_path / "league.json").write_text(json.dumps(league))
    client = AsyncMock(spec=SleeperClient)
    client.league.return_value = league
    player = {
        "roster_id": 1,
        "league_id": "1",
        "players": ["p"],
        "reserve": None,
        "owner_id": "private",
    }
    client.rosters.side_effect = [[player], [], [player], [player]]
    client.transactions.return_value = [{"status": "pending"}]
    with pytest.raises(ValueError, match="changed"):
        asyncio.run(capture(tmp_path, client))
    target = tmp_path / "ownership"
    assert not target.exists()
    asyncio.run(capture(tmp_path, client))
    assert "private" not in (target / "rosters.json").read_text()
    assert (target / "transactions-0.json").read_text() == "[]"
    with pytest.raises(FileExistsError):
        asyncio.run(capture(tmp_path, client))
