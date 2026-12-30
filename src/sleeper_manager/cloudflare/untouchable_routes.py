"""Save a member's untouchable players, and read who is untouchable or on the trade block."""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.integrations.sleeper.trade_block import parse_trade_block
from sleeper_manager.persistence.members import Member
from sleeper_manager.persistence.untouchables import D1Untouchables
from sleeper_manager.trades.league import owned_roster_id

UNTOUCHABLES_POST = "/manage/untouchables"
TRADE_BLOCK_WAIT = 3.0
"""Seconds. The trade page works without the trade block, so it never waits long for it."""
_NOT_SAVED = "Untouchables not saved"


async def team_untouchables(
    env: Any, rosters: Sequence[Mapping[str, Any]]
) -> dict[int, frozenset[str]]:
    """Marks by roster id, leaving out players who are no longer on that roster."""
    return marked_players(await D1Untouchables(env.sleeper_manager_state).by_user(), rosters)


def marked_players(
    marks: Mapping[str, frozenset[str]], rosters: Sequence[Mapping[str, Any]]
) -> dict[int, frozenset[str]]:
    """One read of the marks can serve several versions of the rosters."""
    players = _players_by_team(rosters)
    return {
        roster_id: marked & players[roster_id]
        for user, marked in marks.items()
        if (roster_id := owned_roster_id(rosters, user)) is not None
    }


async def read_trade_block(
    sleeper: CloudflareSleeperClient, league_id: str
) -> dict[str, int] | None:
    """None when Sleeper does not give a usable answer in time."""
    try:
        rows = await asyncio.wait_for(sleeper.league_players(league_id), TRADE_BLOCK_WAIT)
        return parse_trade_block(rows)
    except Exception as error:
        print(f"Trade block unavailable: {type(error).__name__}")
        return None


def current_listings(
    trade_block: Mapping[str, int], rosters: Sequence[Mapping[str, Any]]
) -> dict[int, frozenset[str]]:
    """Listed players by roster id. Sleeper keeps a listing after the player leaves the team."""
    return {
        roster_id: frozenset(player for player in players if trade_block.get(player) == roster_id)
        for roster_id, players in _players_by_team(rosters).items()
    }


async def save_untouchable(
    values: Mapping[str, str], env: Any, fetcher: Any, member: Member, *, now: datetime
) -> FormPage:
    """Mark or unmark one player on the member's own team, and answer with all their marks."""
    player = values.get("player")
    untouchable = {"true": True, "false": False}.get(values.get("untouchable", ""))
    if not player or untouchable is None:
        return message_page(_NOT_SAVED, 400, "Reload the page and try again.")
    try:
        rosters = await CloudflareSleeperClient(fetcher).rosters(str(env.SLEEPER_LEAGUE_ID))
        roster_id = owned_roster_id(rosters, member.sleeper_user_id or "")
        if roster_id is None:
            return message_page("No team", 403, "Your team is no longer in this league.")
        roster = _players_by_team(rosters)[roster_id]
        if player not in roster:
            return message_page(_NOT_SAVED, 409, "That player is no longer on your team.")
        marks = await D1Untouchables(env.sleeper_manager_state).mark(
            member.member_id, player, untouchable, roster=roster, now=now
        )
    except Exception as error:
        print(f"Untouchables unavailable: {type(error).__name__}")
        return message_page(_NOT_SAVED, 503, "Try again shortly.")
    data: dict[str, object] = {"status": "untouchables", "players": sorted(marks)}
    return page("Untouchables", "", data=data)


def _players_by_team(rosters: Sequence[Mapping[str, Any]]) -> dict[int, frozenset[str]]:
    return {
        int(roster["roster_id"]): frozenset(
            (*(roster.get("players") or ()), *(roster.get("reserve") or ()))
        )
        for roster in rosters
    }


__all__ = (
    "UNTOUCHABLES_POST",
    "current_listings",
    "marked_players",
    "read_trade_block",
    "save_untouchable",
    "team_untouchables",
)
