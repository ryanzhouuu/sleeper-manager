"""What the trade page needs to start: teams, players and the weeks a trade can begin."""

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.pending_rosters import LeagueRead, pending_view, read_pending
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.untouchable_routes import read_trade_block
from sleeper_manager.persistence.members import D1Members, Member
from sleeper_manager.persistence.untouchables import D1Untouchables
from sleeper_manager.trades.league import owned_roster_id, team_names


class TeamGone(Exception):
    """Sleeper answered, and the member no longer owns a team."""


async def trade_setup(
    env: Any, fetcher: Any, member: Member, *, now: datetime
) -> dict[str, object]:
    sleeper = CloudflareSleeperClient(fetcher)
    read = await read_league(env, sleeper)
    me = own_team(read.rosters, member)
    plan, _ = await asyncio.gather(
        read_pending(
            env,
            sleeper,
            read.rosters,
            read.league,
            week=read.week,
            now=now,
            users=read.users,
            catalog=read.catalog,
        ),
        D1Members(env.sleeper_manager_state).refresh_team_names(
            team_names(read.rosters, read.users)
        ),
    )
    return {
        "status": "trade_setup",
        "week": read.week,
        "last_start_week": read.last_start_week,
        "me": me,
        "trade_block": read.trade_block is not None,
        "finder_enabled": finder_enabled(env) and member.can_search,
        "teams": read.teams(read.rosters),
        "pending": pending_view(plan, read, commissioner=member.commissioner),
    }


async def read_league(env: Any, sleeper: CloudflareSleeperClient) -> LeagueRead:
    league_id = str(env.SLEEPER_LEAGUE_ID)
    (week, last_start_week, league), rosters, users, catalog, trade_block = await asyncio.gather(
        league_weeks(sleeper, league_id),
        sleeper.rosters(league_id),
        sleeper.users(league_id),
        sleeper.players(),
        read_trade_block(sleeper, league_id),
    )
    marks = await D1Untouchables(env.sleeper_manager_state).by_user()
    return LeagueRead(week, last_start_week, league, rosters, users, catalog, trade_block, marks)


def own_team(rosters: Sequence[Mapping[str, Any]], member: Member) -> int:
    roster_id = owned_roster_id(rosters, member.sleeper_user_id or "")
    if roster_id is None:
        raise TeamGone
    return roster_id


def finder_enabled(env: Any) -> bool:
    return str(getattr(env, "TRADE_FINDER_ENABLED", "")) == "1"


async def league_weeks(
    sleeper: CloudflareSleeperClient, league_id: str
) -> tuple[int, int, dict[str, Any]]:
    """The current week, the last one a trade can start in before the playoffs, and the league."""
    state, league = await asyncio.gather(sleeper.state(), sleeper.league(league_id))
    return int(state["week"]), int(league["settings"]["playoff_week_start"]) - 1, league


__all__ = (
    "TeamGone",
    "finder_enabled",
    "league_weeks",
    "own_team",
    "read_league",
    "trade_setup",
)
