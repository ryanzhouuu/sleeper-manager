"""Collect Sleeper and ESPN data for one trade analysis."""

import asyncio
import sys
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import fmean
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
from sleeper_manager.trades.history import transactions
from sleeper_manager.trades.league import owned_roster_id, pickup_order, player_name, team_rosters
from sleeper_manager.trades.models import (
    GameRow,
    LeagueValues,
    Offer,
    PlayerOutlook,
    TeamRoster,
    TradeRefusal,
    TradeSide,
    game_row,
    offer_sides,
)
from sleeper_manager.trades.outlook import (
    DEFAULT_SETTINGS,
    LevelSource,
    PlayerHistory,
    forecast_level,
    observed_extras,
    player_level,
    player_outlook,
)
from sleeper_manager.trades.roles import adjust_role
from sleeper_manager.trades.snapshot import SlowSources, fetch_slow_sources, usable, with_roles
from sleeper_manager.trades.team_totals import TradeInputs, roster_players
from sleeper_manager.trades.weeks import FANTASY_ZONE, games_by_week, player_week

FREE_AGENT_COUNT = 60
ASSUMED_ABSENCE = timedelta(days=14)
PLAYOFF_WEEKS = 3
_DAY_TO_DAY = frozenset({"DTD", "GTD"})
_BENCH_SLOTS = frozenset({"BN", "IR"})
_RESERVE_SETTINGS = {
    "Out": "reserve_allow_out",
    "Doubtful": "reserve_allow_doubtful",
    "DTD": "reserve_allow_dtd",
    "GTD": "reserve_allow_dtd",
    "Sus": "reserve_allow_sus",
    "SUS": "reserve_allow_sus",
    "NA": "reserve_allow_na",
    "DNR": "reserve_allow_dnr",
}


@dataclass(frozen=True, slots=True)
class _Sources:
    """``slow`` may come from the daily save; everything else is current."""

    week: int
    league: Mapping[str, Any]
    rosters: Sequence[Mapping[str, Any]]
    users: Sequence[Mapping[str, Any]]
    catalog: Mapping[str, Mapping[str, Any]]
    injuries: Sequence[PlayerAvailability]
    slow: SlowSources


async def league_values(
    request: LeagueValues, fetch: Callable[..., Awaitable[Any]], *, now: datetime, saved: object
) -> dict[str, object]:
    """Price every NBA player, listing rostered and traded ones even without a projection."""
    with _source_errors():
        sources = await _fetch_sources(request, fetch, now, saved)
        if owned_roster_id(sources.rosters, request.user_id) is None:
            raise TradeRefusal("invalid_request", "The configured owner has no roster.")
        deals = await transactions(
            CloudflareSleeperClient(fetch), request.league_id, first=0, last=sources.week
        )
        rostered = {p for roster in sources.rosters for p in roster["players"] or ()}
        listed = rostered.union(*(deal.adds for deal in deals))
        players = sorted(listed.union(_nba_players(sources.catalog)))
        free_agents, projections = _projections(sources, now, players, {}, (LevelSource.BLEND,))
        playoff = int(sources.league["settings"]["playoff_week_start"])
        weeks = tuple(range(sources.week + 1, playoff + PLAYOFF_WEEKS))
        if not weeks:
            raise TradeRefusal("invalid_request", "No future weeks remain this season.")
        games = games_by_week(
            sources.slow.schedules, weeks=weeks, current_week=sources.week, now=now
        )
        scores = {
            p: fmean(player_week(outlook, games.get((outlook.team, w), ())).mean for w in weeks)
            for p, outlook in projections[LevelSource.BLEND].items()
            if outlook.team
        }
        best = max((p for p in free_agents if p in scores), key=scores.__getitem__, default=None)
        return {
            "schema": 1,
            "data_from": sources.slow.taken_on.isoformat(),
            "start_week": weeks[0],
            "trades": [deal.summary(sources.catalog) for deal in deals],
            "weekly_points": {
                p: round(scores[p], 1) if p in scores else None
                for p in players
                if p in scores or p in listed
            },
            "replacement": {
                "name": player_name(best, sources.catalog),
                "weekly_points": round(scores[best], 1),
            }
            if best
            else None,
        }


async def load_inputs(
    request: Offer,
    fetch: Callable[..., Awaitable[Any]],
    *,
    now: datetime,
    saved: object = None,
) -> TradeInputs:
    """Fetch, check the offer against current rosters, and normalize."""
    with _source_errors():
        sources = await _fetch_sources(request, fetch, now, saved)
        return _normalize(request, sources, now)


@contextmanager
def _source_errors() -> Iterator[None]:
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


async def _fetch_sources(
    request: Offer | LeagueValues,
    fetch: Callable[..., Awaitable[Any]],
    now: datetime,
    saved: object,
) -> _Sources:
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
    return _Sources(week, league, rosters, users, catalog, injuries.records, slow)


def _normalize(request: Offer, sources: _Sources, now: datetime) -> TradeInputs:
    league, catalog = sources.league, sources.catalog
    playoff_start = int(league["settings"]["playoff_week_start"])
    if not sources.week < request.start_week < playoff_start:
        raise TradeRefusal(
            "invalid_request",
            f"The trade must start between week {sources.week + 1} and week {playoff_start - 1}.",
        )
    teams = team_rosters(sources.rosters, sources.users)
    sides = offer_sides(request, owned_roster_id(sources.rosters, request.user_id))
    if any(side.roster_id not in teams for side in sides):
        raise TradeRefusal("invalid_request", "Pick teams in this league.")
    participants = tuple(teams[s.roster_id] for s in sides)
    rostered = tuple(player for team in participants for player in roster_players(team))
    sent = {p for side in sides for p in side.give}
    names = {
        player: player_name(player, catalog)
        for player in {*catalog, *rostered, *sent, *(p for s in sides for p in s.drops)}
    }
    _check_rosters(sides, teams, names)
    priority, priority_note = pickup_order(sources.rosters, sides)
    free_agents, outlooks = _projections(
        sources, now, rostered, request.returns, tuple(LevelSource)
    )
    unknown = [player for player in rostered if player not in outlooks[LevelSource.BLEND]]
    traded = [names[player] for player in unknown if player in sent]
    if traded:
        raise TradeRefusal(
            "missing_estimate", f"There is no estimate for {', '.join(traded)}.", traded
        )
    weeks = tuple(range(request.start_week, playoff_start + PLAYOFF_WEEKS))
    return TradeInputs(
        mine=participants[0],
        theirs=participants[1],
        additional=participants[2:],
        priority=priority,
        free_agents=free_agents,
        outlooks=outlooks,
        names=names,
        reserve_eligible=frozenset(
            player for player in rostered if _reserve_allowed(player, sources)
        ),
        games=games_by_week(
            sources.slow.schedules, weeks=weeks, current_week=sources.week, now=now
        ),
        slots=tuple(slot for slot in league["roster_positions"] if slot not in _BENCH_SLOTS),
        active_limit=sum(slot != "IR" for slot in league["roster_positions"]),
        reserve_limit=int(league["settings"].get("reserve_slots") or 0),
        weeks=weeks,
        playoff_start=playoff_start,
        warnings=tuple(f"No estimate for {names[player]}; counted as zero." for player in unknown)
        + ((priority_note,) if len(sides) > 2 else ()),
        data_from=sources.slow.taken_on,
    )


def _projections(
    sources: _Sources,
    now: datetime,
    rostered: Sequence[str],
    overrides: Mapping[str, date],
    levels: Sequence[LevelSource],
) -> tuple[tuple[str, ...], dict[LevelSource, dict[str, PlayerOutlook]]]:
    """Share the same projected free-agent pool and injury assumptions across both views."""
    league, catalog = sources.league, sources.catalog
    policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
    today = now.astimezone(FANTASY_ZONE).date()
    histories = _histories(sources.slow.stats, policy, sources.slow.taken_on)
    forecasts = {
        row["player_id"]: forecast_level(row["stats"], policy)
        for row in sources.slow.forecast
        if "pts" in (row.get("stats") or {})
    }
    free_agents = _free_agents(sources, histories, forecasts)
    players = tuple(dict.fromkeys((*rostered, *free_agents)))
    profiles = sources.slow.profiles or {}
    needed = dict.fromkeys(players)
    for player in players:
        if player in profiles:
            needed.update(dict.fromkeys(link.player for link in profiles[player].links))
    teams = {p: normalize_team(catalog.get(p, {}).get("team")) for p in needed}
    returns = _return_dates(overrides, sources, tuple(needed), today)
    dates = {p: day for p, (day, _) in returns.items()}

    outlooks: dict[LevelSource, dict[str, PlayerOutlook]] = {}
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
                settings=DEFAULT_SETTINGS,
                returns_on=returns.get(player, (None, None))[0],
                return_source=returns.get(player, (None, None))[1],
            )
            for player in players
        }
        outlooks[source] = {
            player: adjust_role(outlook, histories[player], profiles[player], teams, dates, source)
            if player in profiles and player in histories
            else outlook
            for player, outlook in found.items()
            if outlook is not None
        }
    return free_agents, outlooks


def _check_rosters(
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


def _histories(
    rows: Sequence[Mapping[str, Any]], policy: ScoringPolicy, taken_on: date
) -> dict[str, PlayerHistory]:
    """Skip rows from ``taken_on``: an unfinished game looks the same as a missed one."""
    games: dict[str, list[GameRow]] = defaultdict(list)
    lines: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for raw in rows:
        row = game_row(raw, policy)
        if row.played_on >= taken_on:
            continue
        games[row.player_id].append(row)
        if row.points is not None:
            lines[row.player_id].append(raw["stats"])
    return {
        player: PlayerHistory(tuple(found), observed_extras(lines[player], policy))
        for player, found in games.items()
    }


def _nba_players(catalog: Mapping[str, Mapping[str, Any]]) -> tuple[str, ...]:
    return tuple(
        player
        for player, record in catalog.items()
        if record.get("team") and record.get("fantasy_positions")
    )


def _free_agents(
    sources: _Sources, histories: Mapping[str, PlayerHistory], forecasts: Mapping[str, float]
) -> tuple[str, ...]:
    """The best unrostered players, without those ruled out since before the season.

    ESPN lists a return date even for a player who has stepped away from basketball.
    """
    taken = {player for roster in sources.rosters for player in roster["players"] or ()}
    levels = {}
    for player in _nba_players(sources.catalog):
        if player in taken:
            continue
        history = histories.get(player, PlayerHistory((), 0.0))
        scores = [row.points for row in history.rows if row.points is not None]
        injury = sources.catalog[player].get("injury_status")
        if not scores and injury and injury not in _DAY_TO_DAY:
            continue
        level = player_level(
            forecasts.get(player), scores, history.extras, LevelSource.BLEND, DEFAULT_SETTINGS
        )
        if level is not None:
            levels[player] = level
    return tuple(sorted(levels, key=lambda player: -levels[player])[:FREE_AGENT_COUNT])


def _return_dates(
    overrides: Mapping[str, date], sources: _Sources, players: Sequence[str], today: date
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


def _reserve_allowed(player: str, sources: _Sources) -> bool:
    status = sources.catalog.get(player, {}).get("injury_status")
    setting = _RESERVE_SETTINGS.get(status) if isinstance(status, str) else None
    return setting is not None and bool(sources.league["settings"].get(setting))


__all__ = ("league_values", "load_inputs")
