"""Read offers and searches from posted forms.

League, manager and default team come from the server. Malformed fields keep a value that
request parsing rejects, so nothing falls back to a different trade.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import (
    LeagueValues,
    MultiTradeRequest,
    Offer,
    TradeRefusal,
    parse_trade_request,
)
from sleeper_manager.trades.pending_trade import PendingTrade, pending_payload

type ByTeam = Mapping[int, frozenset[str]]
_NOBODY: Mapping[str, int] = MappingProxyType({})


def read_offer(
    values: Mapping[str, str],
    *,
    league_id: str,
    user_id: str,
    roster_id: int,
    pending: tuple[PendingTrade, ...] = (),
    leaving: Mapping[str, int] = _NOBODY,
) -> Offer:
    """Raise ``TradeRefusal`` with a reason the manager can act on.

    ``leaving`` maps players to the week a later pending trade moves them.
    """
    mode = values.get("mode")
    try:
        request = parse_trade_request(
            {
                "schema": 1,
                "mode": mode,
                "sides": json.loads(values.get("sides", "null")) if mode == "multi" else None,
                "league_id": league_id,
                "user_id": user_id,
                "my_roster_id": _chosen_team(values, "my_roster_id") or roster_id,
                "their_roster_id": _integer(values, "their_roster_id"),
                **{
                    side: _listed(values, side)
                    for side in ("give", "get", "my_drops", "their_drops")
                },
                "returns": _return_dates(values),
                "start_week": start_week(values),
                "pending": pending_payload(pending),
            }
        )
    except (ValueError, RecursionError) as error:
        raise _invalid("Could not read the teams in the trade.") from error
    if isinstance(request, FinderRequest | LeagueValues):
        raise _invalid("Could not read the trade.")
    named = (
        [player for side in request.sides for player in (*side.give, *side.drops)]
        if isinstance(request, MultiTradeRequest)
        else [*request.give, *request.get, *request.my_drops, *request.their_drops]
    )
    _refuse_leaving(named, leaving)
    return request


def read_search(
    values: Mapping[str, str],
    *,
    league_id: str,
    user_id: str,
    roster_id: int,
    untouchable: ByTeam,
    on_block: ByTeam | None,
    pending: tuple[PendingTrade, ...] = (),
    leaving: Mapping[str, int] = _NOBODY,
) -> FinderRequest:
    """Raise ``TradeRefusal`` with a reason the manager can act on.

    The server decides who is untouchable or on the trade block; any such list in the form
    is ignored. ``on_block`` is None when Sleeper did not say.
    """
    mine = _chosen_team(values, "my_roster_id") or roster_id
    theirs = _chosen_team(values, "their_roster_id")
    give, get = _listed(values, "give"), _listed(values, "get")
    _refuse_leaving([*give, *get], leaving)
    protected = _on_teams(untouchable, lambda team: team == mine)

    def searched(team: int) -> bool:
        return team != mine and theirs in (None, team)

    off_limits = _on_teams(untouchable, searched)
    if {*give, *get} & {*protected, *off_limits}:
        raise _invalid("One of those players is now untouchable. Reload the rosters.")
    listed = None
    if _only_listed(values):
        if on_block is None:
            raise _invalid(
                "Sleeper's trade block is unavailable. Try again, or turn off that setting."
            )
        listed = [player for player in _on_teams(on_block, searched) if player not in off_limits]
        if not listed and not get:
            raise _invalid("No one on the trade block matches this search.")
    request = parse_trade_request(
        {
            "schema": 1,
            "mode": "finder",
            "league_id": league_id,
            "user_id": user_id,
            "my_roster_id": mine,
            "their_roster_id": theirs,
            "start_week": start_week(values),
            "pending": pending_payload(pending),
            "give": give,
            "get": get,
            "protected": protected,
            "off_limits": off_limits,
            "on_block": listed,
            **{side: _flag(values, side) for side in ("expand_give", "expand_get")},
            "favor_recent": _flag({"favor_recent": "false", **values}, "favor_recent"),
            **{field: values.get(field) for field in ("my_drops", "their_drops", "returns")},
        }
    )
    if not isinstance(request, FinderRequest):
        raise _invalid("Could not read the search.")
    return request


def uses_pending(values: Mapping[str, str]) -> bool:
    """Only the switch is read. The server decides which trades count."""
    chosen = _flag({"pending": "false", **values}, "pending")
    if chosen is None:
        raise _invalid("Say whether to use pending trades.")
    return chosen


def start_week(values: Mapping[str, str]) -> int | None:
    return _integer(values, "start_week")


def _refuse_leaving(named: Sequence[str], leaving: Mapping[str, int]) -> None:
    weeks = [leaving[player] for player in named if player in leaving]
    if weeks:
        raise _invalid(
            f"One of those players leaves in week {min(weeks)}. "
            "Pick a later start week, or turn off pending trades."
        )


def _only_listed(values: Mapping[str, str]) -> bool:
    """A page loaded before the setting existed leaves it out."""
    chosen = _flag({"on_block_only": "false", **values}, "on_block_only")
    if chosen is None:
        raise _invalid("Say whether to add only players on the trade block.")
    return chosen


def _on_teams(players: ByTeam, included: Callable[[int], bool]) -> list[str]:
    return sorted(player for team, marked in players.items() if included(team) for player in marked)


def _invalid(text: str) -> TradeRefusal:
    return TradeRefusal("invalid_request", text)


def _listed(values: Mapping[str, str], field: str) -> list[str]:
    return [item for item in values.get(field, "").split(",") if item]


def _integer(values: Mapping[str, str], field: str) -> int | None:
    text = values.get(field, "")
    return int(text) if text.isdecimal() else None


def _chosen_team(values: Mapping[str, str], field: str) -> int | str | None:
    """Keep malformed text, so parsing rejects it instead of assuming the default team."""
    return _integer(values, field) or values.get(field) or None


def _flag(values: Mapping[str, str], field: str) -> bool | None:
    return {"true": True, "false": False}.get(values.get(field, ""))


def _return_dates(values: Mapping[str, str]) -> dict[str, str]:
    """A pair without a date keeps an empty one, which request parsing rejects."""
    pairs = (item.partition(":") for item in _listed(values, "returns"))
    return {player: day for player, _, day in pairs}


__all__ = ("ByTeam", "read_offer", "read_search", "start_week", "uses_pending")
