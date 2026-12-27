"""Claim a team, and let the commissioner decide who joins."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from sleeper_manager.cloudflare.access import Viewer, denied, proven_form
from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.member_profiles import sleeper_profile
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.persistence.members import D1Members, Member
from sleeper_manager.trades.league import TeamOwner, owned_roster_id, team_names, team_owners

_METHODS = {
    "/manage/teams": ("GET",),
    "/manage/claim": ("POST",),
    "/manage/members": ("GET", "POST"),
}
MEMBER_PATHS = frozenset(_METHODS)


@dataclass(frozen=True, slots=True)
class _League:
    """Sleeper's rosters and users, and the teams nobody has joined."""

    rosters: Sequence[Mapping[str, Any]]
    users: Sequence[Mapping[str, Any]]
    open_teams: Mapping[int, TeamOwner]


async def member_page(
    request: Any, env: Any, fetcher: Any, viewer: Viewer, *, now: datetime
) -> FormPage:
    path = urlparse(str(request.url)).path
    if request.method not in _METHODS[path]:
        return page("Method not allowed", "", status=405)
    managing = path == "/manage/members"
    if viewer.member is None or (not viewer.commissioner if managing else viewer.approved):
        return denied(viewer)
    members = D1Members(env.sleeper_manager_state)
    values: dict[str, str] = {}
    if request.method == "POST":
        form = await proven_form(request, viewer)
        if isinstance(form, FormPage):
            return form
        values = form
    if managing:
        problem = await _change(members, values, now) if request.method == "POST" else None
        return problem or await _members(members, env, fetcher)
    try:
        teams = (await _load_league(members, env, fetcher)).open_teams
    except Exception as error:
        print(f"Teams unavailable: {type(error).__name__}")
        return message_page("League unavailable", 503, "Sleeper did not answer. Try again shortly.")
    if path == "/manage/teams":
        listed = [
            {"roster_id": roster_id, "name": owner.team, "manager": owner.manager}
            for roster_id, owner in teams.items()
        ]
        return page("Teams", "", data={"status": "teams", "teams": listed})
    return await _claim(members, viewer.member, teams, values, now)


async def _claim(
    members: D1Members,
    member: Member,
    teams: Mapping[int, TeamOwner],
    values: Mapping[str, str],
    now: datetime,
) -> FormPage:
    choice = values.get("roster_id", "")
    owner = teams.get(int(choice)) if choice.isdecimal() else None
    if owner is None or not await members.claim(member.member_id, owner.user_id, owner.team, now):
        return message_page("Team unavailable", 409, "That team is not available.")
    saved = page("Saved", "", status=303)
    return replace(saved, headers={**saved.headers, "location": "/"})


async def _load_league(members: D1Members, env: Any, fetcher: Any) -> _League:
    """The commissioner's team is never open, even before they sign in."""
    sleeper, league_id = CloudflareSleeperClient(fetcher), str(env.SLEEPER_LEAGUE_ID)
    rosters, users, claimed = await asyncio.gather(
        sleeper.rosters(league_id), sleeper.users(league_id), members.claimed_users()
    )
    await members.refresh_team_names(team_names(rosters, users))
    claimed.add(str(env.SLEEPER_USER_ID))
    taken = {owned_roster_id(rosters, user) for user in claimed}
    open_teams = {
        roster_id: owner
        for roster_id, owner in team_owners(rosters, users).items()
        if roster_id not in taken and owner.user_id not in claimed
    }
    return _League(rosters, users, open_teams)


async def _change(members: D1Members, values: Mapping[str, str], now: datetime) -> FormPage | None:
    """Apply one action; None means it was saved."""
    action, member_id = values.get("action", ""), values.get("id", "")
    claimed_at = values.get("claimed_at", "")
    allowed = {"true": True, "false": False}.get(values.get("allowed", ""))
    conflict = "This member changed. Review them again."
    if action in ("approve", "decline") and claimed_at:
        conflict = "This claim changed. Review it again."
        if action == "approve":
            saved = await members.approve(member_id, claimed_at, now)
        else:
            saved = await members.decline(member_id, claimed_at)
    elif action == "remove":
        saved = await members.remove(member_id)
    elif action == "finder" and allowed is not None:
        saved = await members.allow_finder(member_id, allowed)
    else:
        return message_page("Change not saved", 400, "Reload the page and try again.")
    return None if saved else message_page("Change not saved", 409, conflict)


async def _members(members: D1Members, env: Any, fetcher: Any) -> FormPage:
    """Sleeper adds open teams and profiles, so its outage does not hide the list."""
    league: _League | None = None
    try:
        league = await _load_league(members, env, fetcher)
    except Exception as error:
        print(f"League unavailable: {type(error).__name__}")
    people = await members.everyone()
    data: dict[str, object] = {
        "status": "members",
        "waiting": [
            {**_described(person), "claimed_at": person.claimed_at}
            for person in people
            if not person.approved
        ],
        "joined": [
            {
                **_described(person),
                "commissioner": person.commissioner,
                "finder": person.can_search,
                "joined_at": person.approved_at,
                "last_active_at": person.last_active_at,
                "sleeper": league
                and sleeper_profile(person.sleeper_user_id, league.rosters, league.users),
            }
            for person in people
            if person.approved
        ],
        "open": league and [owner.team for owner in league.open_teams.values()],
    }
    return page("Members", "", data=data)


def _described(person: Member) -> dict[str, object]:
    return {
        "id": person.member_id,
        "name": person.name,
        "email": person.email,
        "team": person.team_name,
    }


__all__ = ("MEMBER_PATHS", "member_page")
