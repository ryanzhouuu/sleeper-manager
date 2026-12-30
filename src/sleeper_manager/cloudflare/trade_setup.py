"""What the trade page needs to start: teams, players and the weeks a trade can begin."""

import asyncio
from typing import Any

from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.untouchable_routes import (
    current_listings,
    read_trade_block,
    team_untouchables,
)
from sleeper_manager.persistence.members import D1Members, Member
from sleeper_manager.trades.league import owned_roster_id, player_name, team_names, team_rosters


class TeamGone(Exception):
    """Sleeper answered, and the member no longer owns a team."""


async def trade_setup(env: Any, fetcher: Any, member: Member) -> dict[str, object]:
    sleeper, league_id = CloudflareSleeperClient(fetcher), str(env.SLEEPER_LEAGUE_ID)
    (week, last_start_week, _), rosters, users, catalog, trade_block = await asyncio.gather(
        league_weeks(sleeper, league_id),
        sleeper.rosters(league_id),
        sleeper.users(league_id),
        sleeper.players(),
        read_trade_block(sleeper, league_id),
    )
    me = own_team(rosters, member)
    await D1Members(env.sleeper_manager_state).refresh_team_names(team_names(rosters, users))
    untouchable = frozenset().union(*(await team_untouchables(env, rosters)).values())
    on_block = frozenset().union(*current_listings(trade_block or {}, rosters).values())

    def player(player_id: str, *, reserve: bool) -> dict[str, object]:
        record = catalog.get(player_id, {})
        return {
            "id": player_id,
            "name": player_name(player_id, catalog),
            "positions": list(record.get("fantasy_positions") or ()),
            "nba_team": record.get("team"),
            "injury_status": record.get("injury_status"),
            "reserve": reserve,
            "untouchable": player_id in untouchable,
            "on_block": player_id in on_block,
        }

    return {
        "status": "trade_setup",
        "week": week,
        "last_start_week": last_start_week,
        "me": me,
        "trade_block": trade_block is not None,
        "finder_enabled": finder_enabled(env) and member.can_search,
        "teams": [
            {
                "roster_id": team.roster_id,
                "name": team.name,
                "players": [
                    *(player(player_id, reserve=False) for player_id in team.active),
                    *(player(player_id, reserve=True) for player_id in team.reserve),
                ],
            }
            for team in team_rosters(rosters, users).values()
        ],
    }


def own_team(rosters: list[dict[str, Any]], member: Member) -> int:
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


__all__ = ("TeamGone", "finder_enabled", "league_weeks", "own_team", "trade_setup")
