"""Collect Sleeper and ESPN data for one trade analysis."""

import asyncio
import sys
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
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
    ProviderPlayer,
    ScheduledGame,
)
from sleeper_manager.domain.nba_season import espn_season_end_year
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.nba.espn import ESPNAPIError
from sleeper_manager.integrations.nba.identity import (
    PlayerIdentityMapper,
    SleeperPlayerIdentity,
)
from sleeper_manager.integrations.nba.mapping import NBA_TEAM_NAMES, normalize_team
from sleeper_manager.trades.models import (
    GameRow,
    PlayerOutlook,
    TeamRoster,
    TradeRefusal,
    TradeRequest,
    game_row,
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
from sleeper_manager.trades.team_totals import TradeInputs
from sleeper_manager.trades.weeks import FANTASY_ZONE, games_by_week

FREE_AGENT_COUNT = 60
MAX_CONCURRENT_REQUESTS = 8
ASSUMED_ABSENCE = timedelta(days=14)
PLAYOFF_WEEKS = 3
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
    week: int
    league: Mapping[str, Any]
    rosters: Sequence[Mapping[str, Any]]
    users: Sequence[Mapping[str, Any]]
    catalog: Mapping[str, Mapping[str, Any]]
    stats: Sequence[Mapping[str, Any]]
    forecast: Sequence[Mapping[str, Any]]
    injuries: Sequence[PlayerAvailability]
    espn_players: Sequence[ProviderPlayer]
    schedules: Mapping[str, Sequence[ScheduledGame]]


async def load_inputs(
    request: TradeRequest, fetch: Callable[..., Awaitable[Any]], *, now: datetime
) -> TradeInputs:
    """Fetch, check the offer against current rosters, and normalize."""
    try:
        sources = await _fetch_sources(request, fetch)
        return _normalize(request, sources, now)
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


async def _fetch_sources(request: TradeRequest, fetch: Callable[..., Awaitable[Any]]) -> _Sources:
    gate = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def limited[T](call: Awaitable[T]) -> T:
        async with gate:
            return await call

    sleeper, espn = CloudflareSleeperClient(fetch), CloudflareESPNProvider(fetch)
    state, league = await asyncio.gather(sleeper.state(), sleeper.league(request.league_id))
    week, season = int(state["week"]), int(league["season"])
    teams = tuple(NBA_TEAM_NAMES)
    rosters, users, catalog, forecast, injuries = await asyncio.gather(
        limited(sleeper.rosters(request.league_id)),
        limited(sleeper.users(request.league_id)),
        limited(sleeper.players()),
        limited(sleeper.season_forecast(season)),
        limited(espn.injuries()),
    )
    stats, espn_rosters, schedules = await asyncio.gather(
        asyncio.gather(
            *(limited(sleeper.weekly_game_stats(season, past)) for past in range(1, week + 1))
        ),
        asyncio.gather(*(limited(espn.team_roster(team)) for team in teams)),
        asyncio.gather(
            *(
                limited(espn.team_schedule(team, espn_season_end_year(str(season))))
                for team in teams
            )
        ),
    )
    if not all(schedule.records for schedule in schedules):
        raise ValueError("A team has no schedule")
    return _Sources(
        week=week,
        league=league,
        rosters=rosters,
        users=users,
        catalog=catalog,
        stats=[row for rows in stats for row in rows],
        forecast=forecast,
        injuries=injuries.records,
        espn_players=[player for roster in espn_rosters for player in roster.records],
        schedules={team: schedule.records for team, schedule in zip(teams, schedules, strict=True)},
    )


def _normalize(request: TradeRequest, sources: _Sources, now: datetime) -> TradeInputs:
    league, catalog = sources.league, sources.catalog
    playoff_start = int(league["settings"]["playoff_week_start"])
    if not sources.week < request.start_week < playoff_start:
        raise TradeRefusal(
            "invalid_request",
            f"The trade must start between week {sources.week + 1} and week {playoff_start - 1}.",
        )
    mine, theirs = _teams(request, sources)
    names = {
        player: _name(player, catalog)
        for player in {
            *catalog,
            *(player for roster in sources.rosters for player in roster["players"] or ()),
            *request.give,
            *request.get,
            *request.my_drops,
            *request.their_drops,
        }
    }
    _check_rosters(request, mine, theirs, names)

    policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
    today = now.astimezone(FANTASY_ZONE).date()
    histories = _histories(sources.stats, policy, today)
    forecasts = {
        row["player_id"]: forecast_level(row["stats"], policy)
        for row in sources.forecast
        if "pts" in (row.get("stats") or {})
    }
    free_agents = _free_agents(sources, histories, forecasts)
    rostered = (*mine.active, *mine.reserve, *theirs.active, *theirs.reserve)
    returns = _return_dates(request, sources, (*rostered, *free_agents), today)

    outlooks: dict[LevelSource, dict[str, PlayerOutlook]] = {}
    for source in LevelSource:
        found = {
            player: player_outlook(
                player,
                names[player],
                tuple(catalog.get(player, {}).get("fantasy_positions") or ()),
                normalize_team(catalog.get(player, {}).get("team")),
                histories.get(player, PlayerHistory((), 0.0)),
                forecasts.get(player),
                source=source,
                settings=DEFAULT_SETTINGS,
                returns_on=returns.get(player, (None, None))[0],
                return_source=returns.get(player, (None, None))[1],
            )
            for player in (*rostered, *free_agents)
        }
        outlooks[source] = {
            player: outlook for player, outlook in found.items() if outlook is not None
        }
    unknown = [player for player in rostered if player not in outlooks[LevelSource.BLEND]]
    traded = [names[player] for player in unknown if player in (*request.give, *request.get)]
    if traded:
        raise TradeRefusal(
            "missing_estimate", f"There is no estimate for {', '.join(traded)}.", traded
        )
    weeks = tuple(range(request.start_week, playoff_start + PLAYOFF_WEEKS))
    return TradeInputs(
        mine=mine,
        theirs=theirs,
        free_agents=free_agents,
        outlooks=outlooks,
        names=names,
        reserve_eligible=frozenset(
            player for player in rostered if _reserve_allowed(player, sources)
        ),
        games=games_by_week(sources.schedules, weeks=weeks, current_week=sources.week, now=now),
        slots=tuple(slot for slot in league["roster_positions"] if slot not in _BENCH_SLOTS),
        active_limit=sum(slot != "IR" for slot in league["roster_positions"]),
        reserve_limit=int(league["settings"].get("reserve_slots") or 0),
        weeks=weeks,
        playoff_start=playoff_start,
        warnings=tuple(f"No estimate for {names[player]}; counted as zero." for player in unknown),
    )


def _teams(request: TradeRequest, sources: _Sources) -> tuple[TeamRoster, TeamRoster]:
    managers = {user["user_id"]: user for user in sources.users}

    def team(raw: Mapping[str, Any]) -> TeamRoster:
        manager = managers.get(raw.get("owner_id"), {})
        name = (manager.get("metadata") or {}).get("team_name") or manager.get("display_name")
        reserve = tuple(raw.get("reserve") or ())
        return TeamRoster(
            roster_id=raw["roster_id"],
            name=name or f"Team {raw['roster_id']}",
            active=tuple(player for player in raw["players"] or () if player not in reserve),
            reserve=reserve,
        )

    mine = [
        roster
        for roster in sources.rosters
        if request.user_id in (roster.get("owner_id"), *(roster.get("co_owners") or ()))
    ]
    theirs = [
        roster for roster in sources.rosters if roster["roster_id"] == request.their_roster_id
    ]
    if len(mine) != 1 or len(theirs) != 1 or mine == theirs:
        raise TradeRefusal("invalid_request", "Pick another team in this league.")
    return team(mine[0]), team(theirs[0])


def _name(player: str, catalog: Mapping[str, Mapping[str, Any]]) -> str:
    record = catalog.get(player, {})
    parts = (record.get("first_name"), record.get("last_name"))
    return record.get("full_name") or " ".join(filter(None, parts)) or f"Player {player}"


def _check_rosters(
    request: TradeRequest, mine: TeamRoster, theirs: TeamRoster, names: Mapping[str, str]
) -> None:
    my_players = {*mine.active, *mine.reserve}
    their_players = {*theirs.active, *theirs.reserve}
    gone = [
        *(player for player in request.give if player not in my_players),
        *(player for player in request.get if player not in their_players),
        *(player for player in request.my_drops if player not in my_players),
        *(player for player in request.their_drops if player not in their_players),
    ]
    if gone:
        listed = [names[player] for player in gone]
        raise TradeRefusal(
            "roster_changed",
            f"Rosters changed: {', '.join(listed)} moved. Reload the rosters and try again.",
            listed,
        )


def _histories(
    rows: Sequence[Mapping[str, Any]], policy: ScoringPolicy, today: date
) -> dict[str, PlayerHistory]:
    """Skip today's rows: an unfinished game looks the same as a missed one."""
    games: dict[str, list[GameRow]] = defaultdict(list)
    lines: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for raw in rows:
        row = game_row(raw, policy)
        if row.played_on >= today:
            continue
        games[row.player_id].append(row)
        if row.points is not None:
            lines[row.player_id].append(raw["stats"])
    return {
        player: PlayerHistory(tuple(found), observed_extras(lines[player], policy))
        for player, found in games.items()
    }


def _free_agents(
    sources: _Sources, histories: Mapping[str, PlayerHistory], forecasts: Mapping[str, float]
) -> tuple[str, ...]:
    taken = {player for roster in sources.rosters for player in roster["players"] or ()}
    levels = {}
    for player, record in sources.catalog.items():
        if player in taken or not record.get("team") or not record.get("fantasy_positions"):
            continue
        history = histories.get(player, PlayerHistory((), 0.0))
        scores = [row.points for row in history.rows if row.points is not None]
        level = player_level(
            forecasts.get(player), scores, history.extras, LevelSource.BLEND, DEFAULT_SETTINGS
        )
        if level is not None:
            levels[player] = level
    return tuple(sorted(levels, key=lambda player: -levels[player])[:FREE_AGENT_COUNT])


def _return_dates(
    request: TradeRequest, sources: _Sources, players: Sequence[str], today: date
) -> dict[str, tuple[date, str]]:
    """When each player is due back, and who says so."""
    identities = [
        SleeperPlayerIdentity(
            player,
            _name(player, sources.catalog),
            sources.catalog.get(player, {}).get("team"),
            None,
        )
        for player in players
    ]
    report = PlayerIdentityMapper().resolve(identities, sources.espn_players)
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
        if player in request.returns:
            returns[player] = (request.returns[player], "yours")
        elif injury is not None and injury.expected_return and injury.expected_return >= today:
            returns[player] = (injury.expected_return, "espn")
        elif out:
            returns[player] = (today + ASSUMED_ABSENCE, "assumed")
    return returns


def _reserve_allowed(player: str, sources: _Sources) -> bool:
    status = sources.catalog.get(player, {}).get("injury_status")
    setting = _RESERVE_SETTINGS.get(status) if isinstance(status, str) else None
    return setting is not None and bool(sources.league["settings"].get(setting))


__all__ = ("load_inputs",)
