"""One league snapshot that every candidate in a search is judged against."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from sleeper_manager.trades.comparison import market_prices
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.grading import WeeklyBySource, average_scores, weekly_by_source
from sleeper_manager.trades.league import owned_roster_id, player_name
from sleeper_manager.trades.models import TeamRoster, TradeRefusal, TradeSide
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, RECENT_SETTINGS, LevelSource
from sleeper_manager.trades.pricing import displayed
from sleeper_manager.trades.sources import (
    Sources,
    check_rosters,
    fetch_sources,
    missing_estimates,
    projections,
    source_errors,
    trade_inputs,
    trade_weeks,
)
from sleeper_manager.trades.team_totals import TradeInputs, roster_players
from sleeper_manager.trades.value import Price


@dataclass(frozen=True, slots=True)
class FinderInputs:
    """``league`` holds the searching team first and every searched opponent after it.

    ``owner`` is the configured user's own team and ``values`` are the prices users see.
    ``unpriced`` lists searched players without one, who can never be offered but still
    hold a roster spot.
    """

    league: TradeInputs
    owner: int | None
    opponents: Mapping[int, TeamRoster]
    weekly: WeeklyBySource
    scores: Mapping[str, float]
    best: str | None
    prices: Mapping[str, Price]
    values: Mapping[str, float | None]
    unpriced: tuple[str, ...]

    @property
    def mine(self) -> TeamRoster:
        return self.league.mine

    def pair(self, opponent: int) -> TradeInputs:
        """The inputs a manual offer to this opponent would load."""
        theirs = self.opponents[opponent]
        return replace(
            self.league,
            theirs=theirs,
            additional=(),
            warnings=missing_estimates(
                (*roster_players(self.mine), *roster_players(theirs)),
                self.league.outlooks[LevelSource.BLEND],
                self.league.names,
            ),
        )


async def load_finder_inputs(
    request: FinderRequest,
    fetch: Callable[..., Awaitable[Any]],
    *,
    now: datetime,
    saved: object = None,
) -> FinderInputs:
    """Fetch and price the league once, after checking every selected player."""
    with source_errors():
        sources = await fetch_sources(request, fetch, now, saved)
        return _normalize(request, sources, now)


def _normalize(request: FinderRequest, sources: Sources, now: datetime) -> FinderInputs:
    weeks = trade_weeks(sources, request.start_week)
    teams = sources.teams
    owner = owned_roster_id(sources.rosters, request.user_id)
    mine = _team(teams, request.my_roster_id or owner)
    opponents = _opponents(request, teams, mine)
    rostered = [p for team in teams.values() for p in roster_players(team)]
    named = {*sources.catalog, *rostered, *request.give, *request.get, *request.protected}
    names = {player: player_name(player, sources.catalog) for player in named}
    check_rosters(_selections(request, mine), teams, names)

    settings = RECENT_SETTINGS if request.favor_recent else DEFAULT_SETTINGS
    projected = projections(sources, now, rostered, {}, tuple(LevelSource), settings)
    league = trade_inputs(
        sources, (mine, *opponents.values()), projected, now=now, weeks=weeks, names=names
    )
    found = price_league(league, owner, opponents, rostered)
    required = [p for p in (*request.give, *request.get) if found.values[p] is None]
    if required:
        listed = [names[player] for player in required]
        raise TradeRefusal(
            "missing_estimate", f"There is no value for {', '.join(listed)}.", listed
        )
    return found


def price_league(
    league: TradeInputs,
    owner: int | None,
    opponents: Mapping[int, TeamRoster],
    rostered: Sequence[str],
) -> FinderInputs:
    """Price every rostered player once; without a benchmark no offer can be compared."""
    weekly = weekly_by_source(league)
    best, prices = market_prices(league, weekly[LevelSource.BLEND])
    if best is None:
        raise TradeRefusal(
            "missing_estimate",
            "Player values are unavailable because no free agent can set the baseline.",
        )
    values = displayed(prices, rostered)
    searched = [p for team in (league.mine, *opponents.values()) for p in roster_players(team)]
    return FinderInputs(
        league=league,
        owner=owner,
        opponents=opponents,
        weekly=weekly,
        scores=average_scores(weekly[LevelSource.BLEND]),
        best=best,
        prices=prices,
        values=values,
        unpriced=tuple(player for player in searched if values[player] is None),
    )


def _team(teams: Mapping[int, TeamRoster], roster_id: int | None) -> TeamRoster:
    if roster_id is None or roster_id not in teams:
        raise TradeRefusal("invalid_request", "Pick teams in this league.")
    return teams[roster_id]


def _opponents(
    request: FinderRequest, teams: Mapping[int, TeamRoster], mine: TeamRoster
) -> dict[int, TeamRoster]:
    if request.their_roster_id is None:
        return {i: teams[i] for i in sorted(teams) if i != mine.roster_id}
    if request.their_roster_id == mine.roster_id:
        raise TradeRefusal("invalid_request", "Pick two different teams in this league.")
    return {request.their_roster_id: _team(teams, request.their_roster_id)}


def _selections(request: FinderRequest, mine: TeamRoster) -> tuple[TradeSide, ...]:
    """Protected players are listed as drops only so the shared ownership check covers them."""
    selected = TradeSide(mine.roster_id, request.give, (), request.protected)
    if request.their_roster_id is None:
        return (selected,)
    return selected, TradeSide(request.their_roster_id, request.get, ())


__all__ = ("FinderInputs", "load_finder_inputs", "price_league")
