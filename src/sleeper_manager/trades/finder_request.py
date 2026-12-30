"""One trade search: the players it must include and what it may add around them."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sleeper_manager.trades.pending_trade import (
    PendingTrade,
    parse_pending,
    pending_field,
    player_ids,
)

MAX_FINDER_PLAYERS = 3
_OFFER_ONLY = ("my_drops", "their_drops", "returns", "sides")


@dataclass(frozen=True, slots=True)
class FinderRequest:
    """Selections are sorted, so equal searches hash alike.

    ``my_roster_id`` of None means the owner's own team; ``their_roster_id`` of None
    searches every opponent. ``protected`` holds the searching team's untouchable players and
    ``off_limits`` the other teams'; none are ever traded or dropped.
    ``on_block`` names the only players the search may add to ``get``, or is None for anyone.
    ``favor_recent`` weights newer games more in every estimate and player value.
    ``pending`` holds the trades in review to apply before searching.
    """

    league_id: str
    user_id: str
    my_roster_id: int | None
    their_roster_id: int | None
    start_week: int
    give: tuple[str, ...]
    get: tuple[str, ...]
    expand_give: bool
    expand_get: bool
    protected: tuple[str, ...]
    favor_recent: bool = False
    off_limits: tuple[str, ...] = ()
    on_block: tuple[str, ...] | None = None
    pending: tuple[PendingTrade, ...] = ()

    @property
    def untouchable(self) -> frozenset[str]:
        return frozenset((*self.protected, *self.off_limits))


def parse_finder_request(payload: Mapping[Any, Any]) -> FinderRequest:
    """Raise ``ValueError`` with a reason the manager can act on."""
    if any(payload.get(field) for field in _OFFER_ONLY):
        raise ValueError("A search cannot name drops or return dates.")
    mine, theirs = _team(payload, "my_roster_id"), _team(payload, "their_roster_id")
    if mine is not None and mine == theirs:
        raise ValueError("Pick two different teams.")
    give, get, protected, off_limits = (
        _players(payload, field) for field in ("give", "get", "protected", "off_limits")
    )
    if not give and not get:
        raise ValueError("Pick at least one player to send or receive.")
    if max(len(give), len(get)) > MAX_FINDER_PLAYERS:
        raise ValueError(f"A search can have at most {MAX_FINDER_PLAYERS} players a side.")
    if get and theirs is None:
        raise ValueError("Pick the team that has the players you want.")
    named = (*give, *get, *protected, *off_limits)
    if len(set(named)) != len(named):
        raise ValueError("A player can only appear once.")
    start_week = payload.get("start_week")
    if type(start_week) is not int:
        raise ValueError("The search is missing a start week.")
    favor_recent = payload.get("favor_recent", False)
    if type(favor_recent) is not bool:
        raise ValueError("Say whether to favor recent games.")
    return FinderRequest(
        league_id=_text(payload, "league_id"),
        user_id=_text(payload, "user_id"),
        my_roster_id=mine,
        their_roster_id=theirs,
        start_week=start_week,
        give=give,
        get=get,
        expand_give=_expands(payload, "expand_give", give),
        expand_get=_expands(payload, "expand_get", get),
        protected=protected,
        favor_recent=favor_recent,
        off_limits=off_limits,
        on_block=None if payload.get("on_block") is None else _players(payload, "on_block"),
        pending=parse_pending(payload.get("pending", [])),
    )


def finder_payload(request: FinderRequest) -> dict[str, object]:
    """The JSON form that ``parse_finder_request`` reads back."""
    return {
        "schema": 1,
        "mode": "finder",
        "league_id": request.league_id,
        "user_id": request.user_id,
        "my_roster_id": request.my_roster_id,
        "their_roster_id": request.their_roster_id,
        "start_week": request.start_week,
        "give": list(request.give),
        "get": list(request.get),
        "expand_give": request.expand_give,
        "expand_get": request.expand_get,
        "protected": list(request.protected),
        "off_limits": list(request.off_limits),
        "on_block": None if request.on_block is None else list(request.on_block),
        "favor_recent": request.favor_recent,
        **pending_field(request.pending),
    }


def _team(payload: Mapping[Any, Any], field: str) -> int | None:
    team = payload.get(field)
    if team is not None and (type(team) is not int or team < 1):
        raise ValueError("Pick a valid team.")
    return team


def _players(payload: Mapping[Any, Any], field: str) -> tuple[str, ...]:
    return tuple(sorted(player_ids(payload, field)))


def _expands(payload: Mapping[Any, Any], field: str, chosen: tuple[str, ...]) -> bool:
    """An empty side has nothing to fix, and a full side has no room to grow."""
    flag = payload.get(field)
    if type(flag) is not bool:
        raise ValueError("Say whether each side may grow.")
    return not chosen or (flag and len(chosen) < MAX_FINDER_PLAYERS)


def _text(payload: Mapping[Any, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value:
        raise ValueError("The search does not name a league and manager.")
    return value


__all__ = ("MAX_FINDER_PLAYERS", "FinderRequest", "finder_payload", "parse_finder_request")
