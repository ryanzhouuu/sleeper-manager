"""Trades the commissioner entered while they are still in league review."""

import json
from collections.abc import Collection, Sequence
from datetime import datetime

from sleeper_manager.persistence.d1 import D1StateRepository
from sleeper_manager.trades.pending import MAX_PENDING
from sleeper_manager.trades.pending_trade import (
    PendingTrade,
    TradeSide,
    parse_sides,
    side_payload,
)


class D1PendingTrades(D1StateRepository):
    async def entries(self, league_id: str) -> tuple[PendingTrade, ...]:
        rows = await self._all(
            "SELECT trade_id,process_week,sides_json,entered_week,entered_at FROM pending_trades "
            "WHERE league_id=? ORDER BY process_week,entered_at,trade_id",
            league_id,
        )
        return tuple(
            PendingTrade(
                trade_id=str(row["trade_id"]),
                week=int(row["process_week"]),
                entered_week=int(row["entered_week"]),
                entered_at=datetime.fromisoformat(row["entered_at"]),
                sides=parse_sides(json.loads(row["sides_json"])),
            )
            for row in map(self._mapping, rows)
        )

    async def add(self, league_id: str, trade: PendingTrade) -> bool:
        """False when the league already has ``MAX_PENDING``."""
        result = await self._run(
            "INSERT INTO pending_trades "
            "(trade_id,league_id,process_week,sides_json,entered_week,entered_at) "
            "SELECT ?,?,?,?,?,? "
            "WHERE (SELECT COUNT(*) FROM pending_trades WHERE league_id=?)<?",
            trade.trade_id,
            league_id,
            trade.week,
            _encode(trade.sides),
            trade.entered_week,
            trade.entered_at.isoformat(),
            league_id,
            MAX_PENDING,
        )
        return self._changes(result) == 1

    async def change(
        self, league_id: str, trade_id: str, week: int, sides: Sequence[TradeSide]
    ) -> bool:
        """False when the entry is gone. Its entry time never changes."""
        result = await self._run(
            "UPDATE pending_trades SET process_week=?,sides_json=? "
            "WHERE league_id=? AND trade_id=?",
            week,
            _encode(sides),
            league_id,
            trade_id,
        )
        return self._changes(result) == 1

    async def remove(self, league_id: str, trade_ids: Collection[str]) -> None:
        await self._run(
            "DELETE FROM pending_trades WHERE league_id=? "
            "AND trade_id IN (SELECT value FROM json_each(?))",
            league_id,
            json.dumps(sorted(trade_ids)),
        )


def _encode(sides: Sequence[TradeSide]) -> str:
    return json.dumps([side_payload(side) for side in sides])


__all__ = ("D1PendingTrades",)
