"""Collect Sleeper and ESPN data for one trade analysis."""

import asyncio
import sys
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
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
from sleeper_manager.trades.history import Transaction, transactions
from sleeper_manager.trades.league import owned_roster_id, player_name, team_rosters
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
from sleeper_manager.trades.replay import before_trade
from sleeper_manager.trades.rosters import Package
from sleeper_manager.trades.snapshot import SlowSources, fetch_slow_sources, usable
from sleeper_manager.trades.team_totals import TradeInputs
from sleeper_manager.trades.weeks import FANTASY_ZONE, games_by_week

FREE_AGENT_COUNT = 60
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
    """``slow`` may come from the daily save; everything else is current."""

    week: int
    league: Mapping[str, Any]
    rosters: Sequence[Mapping[str, Any]]
    users: Sequence[Mapping[str, Any]]
    catalog: Mapping[str, Mapping[str, Any]]
    injuries: Sequence[PlayerAvailability]
    slow: SlowSources
    trade: Transaction | None = None

    @property
    def active_limit(self) -> int:
        return sum(slot != "IR" for slot in self.league["roster_positions"])

    @property
    def reserve_limit(self) -> int:
        return int(self.league["settings"].get("reserve_slots") or 0)


async def load_inputs(
    request: TradeRequest,
    fetch: Callable[..., Awaitable[Any]],
    *,
    now: datetime,
    saved: object = None,
) -> TradeInputs:
    """Check offers against current ownership or verify a completed deal before projecting."""
    try:
        sources = await _fetch_sources(request, fetch, now, saved)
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


async def _fetch_sources(
    request: TradeRequest, fetch: Callable[..., Awaitable[Any]], now: datetime, saved: object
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
    sources = _Sources(week, league, rosters, users, catalog, injuries.records, slow)
    if request.replay is None:
        return sources
    history = await transactions(sleeper, request.league_id, first=request.replay.week, last=week)
    trade, rebuilt = before_trade(
        request,
        rosters,
        history,
        active_limit=sources.active_limit,
        reserve_limit=sources.reserve_limit,
        eligible=lambda p: _reserve_allowed(p, sources),
    )
    return replace(sources, rosters=rebuilt, trade=trade)


def _normalize(request: TradeRequest, sources: _Sources, now: datetime) -> TradeInputs:
    league, catalog = sources.league, sources.catalog
    playoff_start = int(league["settings"]["playoff_week_start"])
    if not sources.week < request.start_week < playoff_start:
        raise TradeRefusal(
            "invalid_request",
            f"The trade must start between week {sources.week + 1} and week {playoff_start - 1}.",
        )
    teams = team_rosters(sources.rosters, sources.users)
    owner = owned_roster_id(sources.rosters, request.user_id)
    mine = teams.get(request.replay.roster_id if request.replay else owner or 0)
    theirs = teams.get(request.their_roster_id)
    if owner is None or mine is None or theirs is None or mine == theirs:
        raise TradeRefusal("invalid_request", "Pick another team in this league.")
    names = {
        player: player_name(player, catalog)
        for player in {
            *catalog,
            *(player for roster in sources.rosters for player in roster["players"] or ()),
            *request.give,
            *request.get,
            *request.my_drops,
            *request.their_drops,
        }
    }
    packages: tuple[Package, ...] = ()
    warnings = []
    if trade := sources.trade:
        packages = tuple(
            Package(
                teams[team],
                *trade.package(team),
                tuple(
                    p for p, sender in trade.drops.items() if sender == team and p not in trade.adds
                ),
            )
            for team in trade.rosters
        )
        for side in packages:
            if len(side.team.active) > sources.active_limit:
                warnings.append(f"{side.team.name} was over today's roster limit before the trade.")
        if trade.other_assets:
            warnings.append("Player projections exclude draft picks and waiver budget.")
        if len(packages) > 2:
            warnings.append(
                f"All {len(packages)} teams exchanged players. Other teams pick up first."
            )
    else:
        _check_rosters(request, mine, theirs, names)

    policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
    today = now.astimezone(FANTASY_ZONE).date()
    histories = _histories(sources.slow.stats, policy, sources.slow.taken_on)
    forecasts = {
        row["player_id"]: forecast_level(row["stats"], policy)
        for row in sources.slow.forecast
        if "pts" in (row.get("stats") or {})
    }
    free_agents = _free_agents(sources, histories, forecasts)
    participants = [side.team for side in packages] if packages else [mine, theirs]
    rostered = tuple(p for team in participants for p in (*team.active, *team.reserve))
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
        games=games_by_week(
            sources.slow.schedules, weeks=weeks, current_week=sources.week, now=now
        ),
        slots=tuple(slot for slot in league["roster_positions"] if slot not in _BENCH_SLOTS),
        active_limit=sources.active_limit,
        reserve_limit=sources.reserve_limit,
        weeks=weeks,
        playoff_start=playoff_start,
        warnings=(*warnings, *(f"No estimate for {names[p]}; counted as zero." for p in unknown)),
        packages=packages,
        data_from=sources.slow.taken_on,
    )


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
