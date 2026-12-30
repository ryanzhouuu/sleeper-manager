"""A pending trade survives storage and requests, and nothing else is read as one."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sleeper_manager.trades.finder_candidates import Candidate
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.grading import _seed
from sleeper_manager.trades.models import (
    MultiTradeRequest,
    TradeRefusal,
    TradeRequest,
    TradeSide,
    parse_trade_request,
    trade_payload,
    validate_pending,
)
from sleeper_manager.trades.pending_trade import PendingTrade, parse_pending, pending_payload
from tests.sleeper_manager.trades.fake_sources import NOW
from tests.sleeper_manager.trades.finder_support import league, search
from tests.sleeper_manager.trades.support import request

PENDING = PendingTrade(
    "t1",
    12,
    10,
    datetime(2026, 12, 22, 17, 30, tzinfo=UTC),
    (TradeSide(6, ("a",), ("x",), ("b",)), TradeSide(3, ("x",), ("a",))),
)
THREE = MultiTradeRequest(
    "L",
    "U",
    (TradeSide(6, ("a",), ("x",)), TradeSide(3, ("x",), ("b",)), TradeSide(7, ("b",), ("a",))),
    {},
    11,
)


@pytest.mark.parametrize("trade", (request(), THREE, search()))
def test_every_request_can_carry_pending_trades(
    trade: TradeRequest | MultiTradeRequest | FinderRequest,
) -> None:
    carrying = replace(trade, pending=(PENDING,))

    assert parse_trade_request(trade_payload(carrying)) == carrying
    assert "pending" not in trade_payload(trade)
    assert parse_trade_request(trade_payload(trade)) == trade
    assert trade.pending == ()


def test_the_json_form_names_every_field() -> None:
    assert pending_payload((PENDING,)) == [
        {
            "id": "t1",
            "week": 12,
            "entered_week": 10,
            "entered_at": "2026-12-22T17:30:00+00:00",
            "sides": [
                {"roster_id": 6, "give": ["a"], "get": ["x"], "drops": ["b"]},
                {"roster_id": 3, "give": ["x"], "get": ["a"], "drops": []},
            ],
        }
    ]
    assert parse_pending(pending_payload((PENDING,))) == (PENDING,)


def _without(field: str) -> dict[str, object]:
    return {key: value for key, value in pending_payload((PENDING,))[0].items() if key != field}


@pytest.mark.parametrize(
    "value",
    (
        {},
        "pending",
        [1],
        [_without("sides")],
        [_without("id")],
        [{**_without("week"), "week": "12"}],
        [{**_without("week"), "week": True}],
        [{**_without("entered_at"), "entered_at": "soon"}],
        [{**_without("entered_at"), "entered_at": "2026-12-22T17:30:00"}],
        [{**_without("sides"), "sides": [{"roster_id": 6, "give": "a"}]}],
    ),
)
def test_unreadable_pending_trades_are_refused(value: object) -> None:
    for payload in (trade_payload(request()), trade_payload(THREE), trade_payload(search())):
        with pytest.raises(TradeRefusal) as refusal:
            parse_trade_request({**payload, "pending": value})
        assert refusal.value.code == "invalid_request"


def test_moves_name_each_players_new_team() -> None:
    assert PENDING.moves == {"x": 6, "a": 3}


def test_requests_without_pending_trades_keep_their_seed() -> None:
    assert _seed(request(), NOW) == 9948228685056967147
    assert _seed(THREE, NOW) == 5049522814735412624
    assert _seed(replace(request(), pending=(PENDING,)), NOW) != _seed(request(), NOW)


def test_a_pending_trade_may_go_one_way_between_two_teams() -> None:
    validate_pending((TradeSide(6, ("a",), ()), TradeSide(3, (), ("a",))))


@pytest.mark.parametrize(
    "sides",
    (
        (TradeSide(6, ("a",), ()),),
        (TradeSide(6, ("a",), ("x",)), TradeSide(6, ("x",), ("a",))),
        (TradeSide(6, ("a",), ()), TradeSide(3, (), ("a",)), TradeSide(7, (), ())),
        (TradeSide(6, ("a", "b"), ()), TradeSide(3, (), ("a",))),
        (TradeSide(6, ("a",), (), ("a",)), TradeSide(3, (), ("a",))),
        (TradeSide(6, ("a",), ()), TradeSide(3, (), ("a",), ("a",))),
        (
            TradeSide(6, tuple("abcdefghi"), ()),
            TradeSide(3, (), tuple("abcde")),
            TradeSide(7, (), tuple("fghi")),
        ),
        (
            TradeSide(6, ("a",), ("x",)),
            TradeSide(3, ("x",), ("a",)),
            TradeSide(7, ("p",), ("q",)),
            TradeSide(8, ("q",), ("p",)),
        ),
    ),
)
def test_impossible_pending_trades_are_refused(sides: tuple[TradeSide, ...]) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        validate_pending(sides)
    assert refusal.value.code == "invalid_request"


def test_finder_offers_carry_the_searchs_pending_trades() -> None:
    inputs = league({6: ("a",), 3: ("x",)}, {"a": 30.0, "x": 30.0})
    swap = Candidate(3, ("a",), ("x",), 300, 300, 0.0)

    offer = swap.offer(replace(search(), pending=(PENDING,)), inputs)

    assert offer.pending == (PENDING,)
