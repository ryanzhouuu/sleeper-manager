"""Pending trades between the fake league's teams, saved as the commissioner would."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

from sleeper_manager.persistence.pending_trades import D1PendingTrades
from sleeper_manager.trades.models import TradeSide
from sleeper_manager.trades.pending_trade import PendingTrade
from tests.sleeper_manager.persistence.test_manager_store import NOW

SWAP = (TradeSide(6, ("b",), ("x",)), TradeSide(3, ("x",), ("b",)))


def one_way(player: str, sender: int, to: int) -> tuple[TradeSide, TradeSide]:
    return TradeSide(sender, (player,), ()), TradeSide(to, (), (player,))


def add_pending(
    env: SimpleNamespace,
    name: str,
    week: int,
    sides: tuple[TradeSide, ...] = SWAP,
    *,
    order: int = 0,
) -> PendingTrade:
    entered = NOW - timedelta(hours=1) + timedelta(minutes=order)
    trade = PendingTrade(name, week, 10, entered, sides)
    assert asyncio.run(D1PendingTrades(env.sleeper_manager_state).add("L", trade))
    return trade


def saved_pending(env: SimpleNamespace) -> tuple[PendingTrade, ...]:
    return asyncio.run(D1PendingTrades(env.sleeper_manager_state).entries("L"))


def completed(trade: PendingTrade, minutes: int = 1) -> dict[str, Any]:
    """Sleeper's row for this trade, finished this long after it was entered."""
    return {
        "transaction_id": f"done-{trade.trade_id}",
        "type": "trade",
        "status": "complete",
        "leg": 10,
        "status_updated": int((trade.entered_at + timedelta(minutes=minutes)).timestamp() * 1000),
        "roster_ids": [side.roster_id for side in trade.sides],
        "adds": trade.moves,
        "drops": {p: side.roster_id for side in trade.sides for p in side.give},
    }


def saved_requests(env: SimpleNamespace) -> list[dict[str, Any]]:
    rows = env.sleeper_manager_state.connection.execute(
        "SELECT request_json FROM trade_analyses ORDER BY rowid"
    ).fetchall()
    return [json.loads(row["request_json"]) for row in rows]
