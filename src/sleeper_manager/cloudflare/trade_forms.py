"""Read offers and searches from posted forms.

League, manager and default team come from the server. Malformed fields keep a value that
request parsing rejects, so nothing falls back to a different trade.
"""

import json
from collections.abc import Callable, Mapping

from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import (
    LeagueValues,
    Offer,
    TradeRefusal,
    parse_trade_request,
)

type ByTeam = Mapping[int, frozenset[str]]


def read_offer(values: Mapping[str, str], *, league_id: str, user_id: str, roster_id: int) -> Offer:
    """Raise ``TradeRefusal`` with a reason the manager can act on."""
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
                "start_week": _integer(values, "start_week"),
            }
        )
    except (ValueError, RecursionError) as error:
        raise _invalid("Could not read the teams in the trade.") from error
    if isinstance(request, FinderRequest | LeagueValues):
        raise _invalid("Could not read the trade.")
    return request


def read_search(
    values: Mapping[str, str],
    *,
    league_id: str,
    user_id: str,
    roster_id: int,
    untouchable: ByTeam,
) -> FinderRequest:
    """Raise ``TradeRefusal`` with a reason the manager can act on.

    The server decides who is untouchable; any such list in the form is ignored.
    """
    mine = _chosen_team(values, "my_roster_id") or roster_id
    theirs = _chosen_team(values, "their_roster_id")
    give, get = _listed(values, "give"), _listed(values, "get")
    protected = _on_teams(untouchable, lambda team: team == mine)
    off_limits = _on_teams(untouchable, lambda team: team != mine and theirs in (None, team))
    if {*give, *get} & {*protected, *off_limits}:
        raise _invalid("One of those players is now untouchable. Reload the rosters.")
    request = parse_trade_request(
        {
            "schema": 1,
            "mode": "finder",
            "league_id": league_id,
            "user_id": user_id,
            "my_roster_id": mine,
            "their_roster_id": theirs,
            "start_week": _integer(values, "start_week"),
            "give": give,
            "get": get,
            "protected": protected,
            "off_limits": off_limits,
            **{side: _flag(values, side) for side in ("expand_give", "expand_get")},
            "favor_recent": _flag({"favor_recent": "false", **values}, "favor_recent"),
            **{field: values.get(field) for field in ("my_drops", "their_drops", "returns")},
        }
    )
    if not isinstance(request, FinderRequest):
        raise _invalid("Could not read the search.")
    return request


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


__all__ = ("ByTeam", "read_offer", "read_search")
