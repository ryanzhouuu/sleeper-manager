"""Pending trades against current rosters, for the trade page and its requests."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.untouchable_routes import current_listings, marked_players
from sleeper_manager.persistence.pending_trades import D1PendingTrades
from sleeper_manager.trades.history import transactions
from sleeper_manager.trades.league import (
    player_name,
    reserve_allowed,
    roster_limits,
    team_rosters,
)
from sleeper_manager.trades.models import TeamRoster
from sleeper_manager.trades.pending import (
    PendingOutcome,
    PendingPlan,
    describe,
    plan_pending,
    with_rosters,
)
from sleeper_manager.trades.team_totals import roster_players


@dataclass(frozen=True, slots=True)
class LeagueRead:
    """One read of Sleeper and saved marks; ``trade_block`` is None when Sleeper did not say."""

    week: int
    last_start_week: int
    league: Mapping[str, Any]
    rosters: Sequence[Mapping[str, Any]]
    users: Sequence[Mapping[str, Any]]
    catalog: Mapping[str, Mapping[str, Any]]
    trade_block: Mapping[str, int] | None
    marks: Mapping[str, frozenset[str]]

    def teams(self, rosters: Sequence[Mapping[str, Any]]) -> list[dict[str, object]]:
        """Teams as the page lists them. A cue counts only while its own team has the player."""
        untouchable = frozenset().union(*marked_players(self.marks, rosters).values())
        on_block = frozenset().union(*current_listings(self.trade_block or {}, rosters).values())

        def player(player_id: str, *, reserve: bool) -> dict[str, object]:
            record = self.catalog.get(player_id, {})
            return {
                "id": player_id,
                "name": player_name(player_id, self.catalog),
                "positions": list(record.get("fantasy_positions") or ()),
                "nba_team": record.get("team"),
                "injury_status": record.get("injury_status"),
                "reserve": reserve,
                "untouchable": player_id in untouchable,
                "on_block": player_id in on_block,
            }

        return [
            {
                "roster_id": team.roster_id,
                "name": team.name,
                "players": [
                    *(player(player_id, reserve=False) for player_id in team.active),
                    *(player(player_id, reserve=True) for player_id in team.reserve),
                ],
            }
            for team in team_rosters(rosters, self.users).values()
        ]


async def read_pending(
    env: Any,
    sleeper: CloudflareSleeperClient,
    rosters: Sequence[Mapping[str, Any]],
    league: Mapping[str, Any],
    *,
    week: int,
    now: datetime,
    users: Sequence[Mapping[str, Any]] = (),
    catalog: Mapping[str, Mapping[str, Any]] | None = None,
) -> PendingPlan:
    """Entries against current rosters; ones Sleeper has completed are deleted.

    Without a catalog nobody counts as eligible for reserve, which never changes who is on a team.
    """
    league_id = str(env.SLEEPER_LEAGUE_ID)
    store = D1PendingTrades(env.sleeper_manager_state)
    teams = team_rosters(rosters, users)
    entries = await store.entries(league_id)
    if not entries:
        return PendingPlan(teams, (), ())
    # Sleeper files a trade under the week it was proposed, which can be before it was entered.
    first = min(week, *(entry.entered_week for entry in entries)) - 1
    completed, _ = await transactions(
        sleeper,
        league_id,
        first=max(0, first),
        last=week,
        now=now,
        days=league["settings"].get("waiver_clear_days", 0),
    )
    plan = plan_pending(
        entries,
        completed,
        teams,
        limits=roster_limits(league),
        reserve_ok=lambda player: reserve_allowed(player, catalog or {}, league),
    )
    if plan.finished:
        await store.remove(league_id, plan.finished)
    return plan


def pending_view(plan: PendingPlan, read: LeagueRead, *, commissioner: bool) -> dict[str, object]:
    """Usable trades, and each processing week's teams that differ from today's."""
    usable = [outcome for outcome in plan.outcomes if not outcome.missing]
    view: dict[str, object] = {
        "trades": [describe(outcome.trade, read.catalog) for outcome in usable],
        "rosters": [
            {"week": week, "teams": _changed_teams(plan, read, week)}
            for week in sorted({outcome.trade.week for outcome in usable})
        ],
    }
    if commissioner:
        view["entries"] = [
            {
                **describe(outcome.trade, read.catalog),
                "entered_at": outcome.trade.entered_at.isoformat(),
                "problem": _problem(outcome, read.catalog),
            }
            for outcome in plan.outcomes
        ]
        view["active_limit"] = roster_limits(read.league)[0]
    return view


def with_leaving(
    untouchable: Mapping[int, frozenset[str]],
    leaving: Mapping[str, int],
    teams: Mapping[int, TeamRoster],
) -> dict[int, frozenset[str]]:
    """Protect players who leave later along with each team's untouchables."""
    return {
        roster_id: untouchable.get(roster_id, frozenset())
        | leaving.keys() & set(roster_players(team))
        for roster_id, team in teams.items()
    }


def _changed_teams(plan: PendingPlan, read: LeagueRead, week: int) -> list[dict[str, object]]:
    teams = plan.teams(week)
    changed = {i for i, team in teams.items() if team != plan.current[i]}
    shown = read.teams(with_rosters(read.rosters, teams))
    return [team for team in shown if team["roster_id"] in changed]


def _problem(outcome: PendingOutcome, catalog: Mapping[str, Mapping[str, Any]]) -> str | None:
    if outcome.missing:
        listed = ", ".join(player_name(player, catalog) for player in outcome.missing)
        verb = "is" if len(outcome.missing) == 1 else "are"
        return f"{listed} {verb} no longer on the sending team."
    if outcome.over_limit:
        listed = ", ".join(outcome.teams[i].name for i in outcome.over_limit)
        needs = "needs" if len(outcome.over_limit) == 1 else "each need"
        return f"{listed} {needs} to drop a player."
    return None


__all__ = ("LeagueRead", "pending_view", "read_pending", "with_leaving")
