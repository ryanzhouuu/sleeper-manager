"""A league keeps up to five pending trades, and never sees another league's."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest

from sleeper_manager.persistence.pending_trades import D1PendingTrades
from sleeper_manager.trades.pending_trade import PendingTrade, TradeSide
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_manager_store import NOW

TRADE = PendingTrade(
    "t1",
    12,
    10,
    NOW,
    (TradeSide(6, ("a",), (), ("b",)), TradeSide(3, (), ("a",))),
)


@pytest.fixture
def store() -> D1PendingTrades:
    return D1PendingTrades(member_database())


def _add(store: D1PendingTrades, trade: PendingTrade, league: str = "L") -> bool:
    return asyncio.run(store.add(league, trade))


def _entries(store: D1PendingTrades, league: str = "L") -> tuple[PendingTrade, ...]:
    return asyncio.run(store.entries(league))


def _numbered(count: int) -> list[PendingTrade]:
    return [
        replace(TRADE, trade_id=f"t{i}", entered_at=NOW + timedelta(minutes=i))
        for i in range(count)
    ]


def test_entries_keep_drops_and_one_way_sides(store: D1PendingTrades) -> None:
    assert _entries(store) == ()
    assert _add(store, TRADE)
    assert _entries(store) == (TRADE,)


def test_a_sixth_trade_is_not_saved(store: D1PendingTrades) -> None:
    trades = _numbered(6)

    assert [_add(store, trade) for trade in trades] == [True] * 5 + [False]
    assert _entries(store) == tuple(trades[:5])


def test_an_edit_keeps_when_it_was_entered(store: D1PendingTrades) -> None:
    _add(store, TRADE)
    sides = (TradeSide(6, ("c",), ("x",)), TradeSide(3, ("x",), ("c",)))

    assert asyncio.run(store.change("L", "t1", 13, sides))

    assert _entries(store) == (replace(TRADE, week=13, sides=sides),)


def test_a_missing_trade_cannot_be_edited(store: D1PendingTrades) -> None:
    assert not asyncio.run(store.change("L", "t1", 13, TRADE.sides))
    assert _entries(store) == ()


def test_only_named_trades_are_removed(store: D1PendingTrades) -> None:
    trades = _numbered(3)
    for trade in trades:
        _add(store, trade)

    asyncio.run(store.remove("L", ["t0", "t2", "gone"]))

    assert _entries(store) == (trades[1],)


def test_leagues_do_not_share_trades(store: D1PendingTrades) -> None:
    for trade in _numbered(5):
        _add(store, trade, "other")

    assert _entries(store) == ()
    assert _add(store, replace(TRADE, trade_id="mine"))
    assert not asyncio.run(store.change("L", "t2", 13, TRADE.sides))
    asyncio.run(store.remove("L", ["t2"]))
    assert _entries(store, "other") == tuple(_numbered(5))
