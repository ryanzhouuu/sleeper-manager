"""Save a member's untouchable players, and read everyone's for the trade page and searches."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.persistence.members import Member
from sleeper_manager.persistence.untouchables import D1Untouchables
from sleeper_manager.trades.league import owned_roster_id

UNTOUCHABLES_POST = "/manage/untouchables"
_NOT_SAVED = "Untouchables not saved"


async def team_untouchables(
    env: Any, rosters: Sequence[Mapping[str, Any]]
) -> dict[int, frozenset[str]]:
    """Marks by roster id, leaving out players who are no longer on that roster."""
    players = _players_by_team(rosters)
    marks = await D1Untouchables(env.sleeper_manager_state).by_user()
    return {
        roster_id: marked & players[roster_id]
        for user, marked in marks.items()
        if (roster_id := owned_roster_id(rosters, user)) is not None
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
        return message_page(_NOT_SAVED, 503, "That could not be saved. Try again shortly.")
    data: dict[str, object] = {"status": "untouchables", "players": sorted(marks)}
    return page("Untouchables", "", data=data)


def _players_by_team(rosters: Sequence[Mapping[str, Any]]) -> dict[int, frozenset[str]]:
    return {
        int(roster["roster_id"]): frozenset(
            (*(roster.get("players") or ()), *(roster.get("reserve") or ()))
        )
        for roster in rosters
    }


__all__ = ("UNTOUCHABLES_POST", "save_untouchable", "team_untouchables")
