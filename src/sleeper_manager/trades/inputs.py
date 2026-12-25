"""Turn one manual offer or league report into checked, normalized inputs."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from statistics import fmean
from typing import Any

from sleeper_manager.trades.league import owned_roster_id, pickup_order, player_name
from sleeper_manager.trades.models import (
    LeagueValues,
    Offer,
    TradeRefusal,
    offer_sides,
)
from sleeper_manager.trades.outlook import (
    LevelSource,
    nba_players,
)
from sleeper_manager.trades.pricing import displayed
from sleeper_manager.trades.sources import (
    PLAYOFF_WEEKS,
    Sources,
    check_rosters,
    fetch_sources,
    projections,
    source_errors,
    starting_slots,
    trade_inputs,
    trade_weeks,
)
from sleeper_manager.trades.team_totals import TradeInputs, roster_players
from sleeper_manager.trades.weeks import games_by_week, player_week


async def league_values(
    request: LeagueValues, fetch: Callable[..., Awaitable[Any]], *, now: datetime, saved: object
) -> dict[str, object]:
    """Price every NBA player, listing rostered and traded ones even without a projection."""
    with source_errors():
        sources = await fetch_sources(request, fetch, now, saved)
        if owned_roster_id(sources.rosters, request.user_id) is None:
            raise TradeRefusal("invalid_request", "The configured owner has no roster.")
        deals = sources.deals
        rostered = {p for team in sources.teams.values() for p in roster_players(team)}
        listed = rostered.union(*(deal.adds for deal in deals))
        players = sorted(listed.union(nba_players(sources.catalog)))
        free_agents, projected, market = projections(
            sources, now, players, {}, (LevelSource.BLEND,)
        )
        playoff = int(sources.league["settings"]["playoff_week_start"])
        weeks = tuple(range(sources.week + 1, playoff + PLAYOFF_WEEKS))
        if not weeks:
            raise TradeRefusal("invalid_request", "No future weeks remain this season.")
        games = games_by_week(
            sources.slow.schedules, weeks=weeks, current_week=sources.week, now=now
        )
        outlooks = projected[LevelSource.BLEND]
        weekly = {
            p: tuple(player_week(o, games.get((o.team or "", w), ())) for w in weeks)
            for p, o in outlooks.items()
        }
        scores = {p: fmean(w.mean for w in rows) for p, rows in weekly.items() if outlooks[p].team}
        best, prices = market.prices(
            outlooks, weekly, games, weeks, playoff, starting_slots(sources), free_agents
        )
        included = [p for p in players if p in scores or p in listed]
        return {
            "schema": 1,
            "data_from": sources.slow.taken_on.isoformat(),
            "start_week": weeks[0],
            "trades": [deal.summary(sources.catalog) for deal in deals],
            "weekly_points": {p: round(scores[p], 1) if p in scores else None for p in included},
            "trade_values": displayed(prices, included),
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
    with source_errors():
        sources = await fetch_sources(request, fetch, now, saved)
        return _normalize(request, sources, now)


def _normalize(request: Offer, sources: Sources, now: datetime) -> TradeInputs:
    weeks = trade_weeks(sources, request.start_week)
    teams, catalog = sources.teams, sources.catalog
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
    check_rosters(sides, teams, names)
    priority, priority_note = pickup_order(sources.rosters, sides)
    projected = projections(sources, now, rostered, request.returns, tuple(LevelSource))
    outlooks = projected[1][LevelSource.BLEND]
    traded = [names[p] for p in rostered if p in sent and p not in outlooks]
    if traded:
        raise TradeRefusal(
            "missing_estimate", f"There is no estimate for {', '.join(traded)}.", traded
        )
    inputs = trade_inputs(
        sources, participants, projected, now=now, weeks=weeks, names=names, priority=priority
    )
    if len(sides) > 2:
        return replace(inputs, warnings=(*inputs.warnings, priority_note))
    return inputs


__all__ = ("league_values", "load_inputs")
