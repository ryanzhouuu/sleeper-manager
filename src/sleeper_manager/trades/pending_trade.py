"""A trade still in league review, and the JSON form that storage and requests share."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class TradeSide:
    """A recipient's get list identifies where each outgoing player lands."""

    roster_id: int
    give: tuple[str, ...]
    get: tuple[str, ...]
    drops: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PendingTrade:
    """``week`` is when Sleeper should process it; ``entered_week`` is when it was added here."""

    trade_id: str
    week: int
    entered_week: int
    entered_at: datetime
    sides: tuple[TradeSide, ...]

    @property
    def moves(self) -> dict[str, int]:
        """Each traded player's new team."""
        return {player: side.roster_id for side in self.sides for player in side.get}


def side_payload(side: TradeSide) -> dict[str, object]:
    return {
        "roster_id": side.roster_id,
        "give": list(side.give),
        "get": list(side.get),
        "drops": list(side.drops),
    }


def parse_side(value: object) -> TradeSide:
    """Raise ``ValueError`` with a reason the manager can act on."""
    if not isinstance(value, Mapping):
        raise ValueError("Each team needs a roster and players.")
    team = value.get("roster_id")
    if type(team) is not int or team < 1:
        raise ValueError("Pick a valid team.")
    return TradeSide(
        team, player_ids(value, "give"), player_ids(value, "get"), player_ids(value, "drops")
    )


def parse_sides(value: object) -> tuple[TradeSide, ...]:
    if not isinstance(value, list):
        raise ValueError("List the teams in the trade.")
    return tuple(parse_side(item) for item in value)


def player_ids(payload: Mapping[Any, Any], field: str) -> tuple[str, ...]:
    values = payload.get(field, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
        raise ValueError("Players must be listed by id.")
    return tuple(values)


def pending_payload(trades: Sequence[PendingTrade]) -> list[dict[str, object]]:
    return [
        {
            "id": trade.trade_id,
            "week": trade.week,
            "entered_week": trade.entered_week,
            "entered_at": trade.entered_at.isoformat(),
            "sides": [side_payload(side) for side in trade.sides],
        }
        for trade in trades
    ]


def parse_pending(value: object) -> tuple[PendingTrade, ...]:
    """Raise ``ValueError`` on any other shape."""
    if not isinstance(value, list):
        raise ValueError("Pending trades must be a list.")
    return tuple(_pending_trade(item) for item in value)


def pending_field(trades: Sequence[PendingTrade]) -> dict[str, object]:
    """Left out when empty, so requests without pending trades match older ones."""
    return {"pending": pending_payload(trades)} if trades else {}


def _pending_trade(value: object) -> PendingTrade:
    if not isinstance(value, Mapping):
        raise ValueError("Each pending trade must be an object.")
    trade_id, week, entered_week = (value.get(key) for key in ("id", "week", "entered_week"))
    if not isinstance(trade_id, str) or not trade_id:
        raise ValueError("A pending trade has no id.")
    if type(week) is not int or type(entered_week) is not int:
        raise ValueError("A pending trade has no week.")
    raw_time = value.get("entered_at")
    if not isinstance(raw_time, str):
        raise ValueError("A pending trade has no entry time.")
    entered_at = datetime.fromisoformat(raw_time)
    if entered_at.tzinfo is None:
        raise ValueError("A pending trade's entry time has no time zone.")
    return PendingTrade(trade_id, week, entered_week, entered_at, parse_sides(value.get("sides")))


__all__ = (
    "PendingTrade",
    "TradeSide",
    "parse_pending",
    "parse_side",
    "parse_sides",
    "pending_field",
    "pending_payload",
    "player_ids",
    "side_payload",
)
