"""Fetch a league once and project its players for offers, searches and the league report."""

import asyncio
import sys
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

from sleeper_manager.cloudflare.providers import (
    CloudflareESPNProvider,
    CloudflareProviderError,
    CloudflareSleeperClient,
)
from sleeper_manager.domain.nba import (
    AvailabilityStatus,
    PlayerAvailability,
)
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.nba.espn import ESPNAPIError
from sleeper_manager.integrations.nba.identity import (
    PlayerIdentityMapper,
    SleeperPlayerIdentity,
)
from sleeper_manager.integrations.nba.mapping import normalize_team
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.history import Transaction, transactions
from sleeper_manager.trades.league import (
    player_name,
    reserve_allowed,
    roster_limits,
    team_rosters,
)
from sleeper_manager.trades.models import (
    LeagueValues,
    Offer,
    PlayerOutlook,
    TeamRoster,
    TradeRefusal,
    TradeSide,
)
from sleeper_manager.trades.outlook import (
    DEFAULT_SETTINGS,
    LevelSource,
    OutlookSettings,
    PlayerHistory,
    forecast_level,
    free_agent_pool,
    nba_players,
    player_histories,
    player_outlook,
)
from sleeper_manager.trades.pending import describe, plan_pending, with_rosters
from sleeper_manager.trades.pending_trade import PendingTrade
from sleeper_manager.trades.pricing import Market
from sleeper_manager.trades.roles import adjust_role
from sleeper_manager.trades.snapshot import SlowSources, fetch_slow_sources, usable, with_roles
from sleeper_manager.trades.team_totals import TradeInputs, roster_players
from sleeper_manager.trades.weeks import FANTASY_ZONE, games_by_week

FREE_AGENT_COUNT = 60
ASSUMED_ABSENCE = timedelta(days=14)
PLAYOFF_WEEKS = 3
_BENCH_SLOTS = frozenset({"BN", "IR"})


@dataclass(frozen=True, slots=True)
class Sources:
    """``slow`` may come from the daily save; everything else is current.

    ``pending`` describes the trades in review that ``rosters`` and ``teams`` already include.
    """

    week: int
    league: Mapping[str, Any]
    rosters: Sequence[Mapping[str, Any]]
    teams: Mapping[int, TeamRoster]
    catalog: Mapping[str, Mapping[str, Any]]
    injuries: Sequence[PlayerAvailability]
    slow: SlowSources
    deals: Sequence[Transaction]
    blocked: frozenset[str]
    pending: tuple[dict[str, object], ...] = ()


@contextmanager
def source_errors() -> Iterator[None]:
    """Keep provider failures out of both public job documents."""
    try:
        yield
    except (
        CloudflareProviderError,
        ESPNAPIError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        print(f"Trade inputs failed: {type(error).__name__}", file=sys.stderr)
        raise TradeRefusal(
            "source_unavailable",
            "Sleeper or ESPN did not return usable data. Try again in a few minutes.",
        ) from error


async def fetch_sources(
    request: Offer | LeagueValues | FinderRequest,
    fetch: Callable[..., Awaitable[Any]],
    now: datetime,
    saved: object,
) -> Sources:
    sleeper = CloudflareSleeperClient(fetch)
    state, league, rosters, users, catalog, injuries = await asyncio.gather(
        sleeper.state(),
        sleeper.league(request.league_id),
        sleeper.rosters(request.league_id),
        sleeper.users(request.league_id),
        sleeper.players(),
        CloudflareESPNProvider(fetch).injuries(),
    )
    week, season = int(state["week"]), int(league["season"])
    slow = usable(saved, season=season, today=now.astimezone(FANTASY_ZONE).date())
    if slow is None:
        slow = await fetch_slow_sources(fetch, season=season, week=week, now=now)
    else:
        slow = await with_roles(slow, sleeper)
    days = league["settings"].get("waiver_clear_days", 0)
    pending = () if isinstance(request, LeagueValues) else request.pending
    recent = min((week, *(trade.entered_week for trade in pending)))
    deals, blocked = await transactions(
        sleeper,
        request.league_id,
        first=0 if isinstance(request, LeagueValues) else max(0, recent - 1),
        last=week,
        now=now,
        days=days,
    )
    sources = Sources(
        week,
        league,
        rosters,
        team_rosters(rosters, users),
        catalog,
        injuries.records,
        slow,
        deals,
        blocked,
    )
    if isinstance(request, LeagueValues) or not pending:
        return sources
    return _after_pending(sources, pending, request.start_week)


def _after_pending(sources: Sources, pending: Sequence[PendingTrade], start_week: int) -> Sources:
    """Rebuild every roster, since offers, searches and free agents all read them."""
    plan = plan_pending(
        pending,
        sources.deals,
        sources.teams,
        limits=roster_limits(sources.league),
        reserve_ok=lambda player: reserve_allowed(player, sources.catalog, sources.league),
    )
    if any(outcome.missing for outcome in plan.outcomes):
        raise TradeRefusal(
            "roster_changed", "Pending trades changed. Reload the rosters and try again."
        )
    teams = plan.teams(start_week)
    return replace(
        sources,
        rosters=with_rosters(sources.rosters, teams),
        teams=teams,
        pending=tuple(describe(trade, sources.catalog) for trade in plan.counted(start_week)),
    )


def starting_slots(sources: Sources) -> tuple[str, ...]:
    return tuple(slot for slot in sources.league["roster_positions"] if slot not in _BENCH_SLOTS)


def trade_weeks(sources: Sources, start_week: int) -> tuple[int, ...]:
    """The start week through the last playoff week; a trade must start before the playoffs."""
    playoff_start = int(sources.league["settings"]["playoff_week_start"])
    if not sources.week < start_week < playoff_start:
        raise TradeRefusal(
            "invalid_request",
            f"The trade must start between week {sources.week + 1} and week {playoff_start - 1}.",
        )
    return tuple(range(start_week, playoff_start + PLAYOFF_WEEKS))


def trade_inputs(
    sources: Sources,
    participants: Sequence[TeamRoster],
    projected: tuple[tuple[str, ...], dict[LevelSource, dict[str, PlayerOutlook]], Market],
    *,
    now: datetime,
    weeks: tuple[int, ...],
    names: Mapping[str, str],
    priority: tuple[int, ...] = (),
) -> TradeInputs:
    """Normalize one offer's teams over projections that already cover the league."""
    free_agents, outlooks, market = projected
    league = sources.league
    active_limit, reserve_limit = roster_limits(league)
    rostered = [player for team in participants for player in roster_players(team)]
    return TradeInputs(
        mine=participants[0],
        theirs=participants[1],
        additional=tuple(participants[2:]),
        priority=priority,
        free_agents=free_agents,
        outlooks=outlooks,
        names=names,
        reserve_eligible=frozenset(
            p for p in rostered if reserve_allowed(p, sources.catalog, league)
        ),
        games=games_by_week(
            sources.slow.schedules, weeks=weeks, current_week=sources.week, now=now
        ),
        slots=starting_slots(sources),
        market=market,
        active_limit=active_limit,
        reserve_limit=reserve_limit,
        weeks=weeks,
        playoff_start=int(league["settings"]["playoff_week_start"]),
        warnings=missing_estimates(rostered, outlooks[LevelSource.BLEND], names),
        data_from=sources.slow.taken_on,
        pending=sources.pending,
    )


def missing_estimates(
    rostered: Sequence[str], outlooks: Mapping[str, PlayerOutlook], names: Mapping[str, str]
) -> tuple[str, ...]:
    return tuple(
        f"No estimate for {names[player]}; counted as zero."
        for player in rostered
        if player not in outlooks
    )


def projections(
    sources: Sources,
    now: datetime,
    rostered: Sequence[str],
    overrides: Mapping[str, date],
    levels: Sequence[LevelSource],
    settings: OutlookSettings = DEFAULT_SETTINGS,
) -> tuple[tuple[str, ...], dict[LevelSource, dict[str, PlayerOutlook]], Market]:
    """Share the same projected free-agent pool and injury assumptions across both views."""
    league, catalog = sources.league, sources.catalog
    policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
    today = now.astimezone(FANTASY_ZONE).date()
    histories = player_histories(sources.slow.stats, policy, sources.slow.taken_on)
    forecasts = {
        row["player_id"]: forecast_level(row["stats"], policy)
        for row in sources.slow.forecast
        if "pts" in (row.get("stats") or {})
    }
    rosters = [roster_players(t) for t in sources.teams.values()]
    taken = {p for team in rosters for p in team}
    free_agents = free_agent_pool(catalog, taken, histories, forecasts, FREE_AGENT_COUNT, settings)
    players = tuple(dict.fromkeys((*rostered, *free_agents)))
    profiles = sources.slow.profiles or {}
    universe = sorted(taken.union(players, nba_players(catalog)))
    needed = dict.fromkeys(universe)
    for player in universe:
        if player in profiles:
            needed.update(dict.fromkeys(link.player for link in profiles[player].links))
    teams = {p: normalize_team(catalog.get(p, {}).get("team")) for p in needed}
    returns = _return_dates(overrides, sources, tuple(needed), today)
    dates = {p: day for p, (day, _) in returns.items()}

    outlooks: dict[LevelSource, dict[str, PlayerOutlook]] = {}
    base = {}
    for source in levels:
        found = {
            player: player_outlook(
                player,
                player_name(player, catalog),
                tuple(catalog.get(player, {}).get("fantasy_positions") or ()),
                teams[player],
                histories.get(player, PlayerHistory((), 0.0)),
                forecasts.get(player),
                source=source,
                settings=settings,
                returns_on=returns.get(player, (None, None))[0],
                return_source=returns.get(player, (None, None))[1],
            )
            for player in (universe if source == LevelSource.BLEND else players)
        }
        if source == LevelSource.BLEND:
            base = {p: o.level for p, o in found.items() if o is not None}
        outlooks[source] = {
            player: adjust_role(
                outlook, histories[player], profiles[player], teams, dates, source, settings
            )
            if player in profiles and player in histories
            else outlook
            for player, outlook in found.items()
            if outlook is not None
        }
    return free_agents, outlooks, Market(rosters, histories, base, sources.blocked)


def check_rosters(
    sides: Sequence[TradeSide], teams: Mapping[int, TeamRoster], names: Mapping[str, str]
) -> None:
    gone = [
        player
        for side in sides
        for player in (*side.give, *side.drops)
        if player not in roster_players(teams[side.roster_id])
    ]
    if gone:
        listed = [names[player] for player in gone]
        raise TradeRefusal(
            "roster_changed",
            f"Rosters changed: {', '.join(listed)} moved. Reload the rosters and try again.",
            listed,
        )


def _return_dates(
    overrides: Mapping[str, date], sources: Sources, players: Sequence[str], today: date
) -> dict[str, tuple[date, str]]:
    """When each player is due back, and who says so."""
    identities = [
        SleeperPlayerIdentity(
            player,
            player_name(player, sources.catalog),
            sources.catalog.get(player, {}).get("team"),
            None,
        )
        for player in players
    ]
    report = PlayerIdentityMapper().resolve(identities, sources.slow.espn_players)
    espn_ids = {mapping.sleeper_id: mapping.espn_id for mapping in report.resolved}
    listed = {injury.player_id: injury for injury in sources.injuries}
    returns: dict[str, tuple[date, str]] = {}
    for player in players:
        injury = listed.get(espn_ids.get(player) or "")
        out = (
            injury.status is AvailabilityStatus.OUT
            if injury is not None
            else sources.catalog.get(player, {}).get("injury_status") == "Out"
        )
        if player in overrides:
            returns[player] = (overrides[player], "yours")
        elif injury is not None and injury.expected_return and injury.expected_return >= today:
            returns[player] = (injury.expected_return, "espn")
        elif out:
            returns[player] = (today + ASSUMED_ABSENCE, "assumed")
    return returns


__all__ = (
    "ASSUMED_ABSENCE",
    "FREE_AGENT_COUNT",
    "PLAYOFF_WEEKS",
    "Sources",
    "check_rosters",
    "fetch_sources",
    "missing_estimates",
    "projections",
    "source_errors",
    "starting_slots",
    "trade_inputs",
    "trade_weeks",
)
