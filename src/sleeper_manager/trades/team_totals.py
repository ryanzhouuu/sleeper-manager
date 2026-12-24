"""Expected weekly points for a roster in each possible future."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.futures import Future
from sleeper_manager.trades.models import PlayerOutlook, TeamRoster
from sleeper_manager.trades.outlook import LevelSource
from sleeper_manager.trades.pricing import Market
from sleeper_manager.trades.weeks import player_week, team_week

type Totals = Sequence[Sequence[float]]


@dataclass(frozen=True, slots=True)
class TradeInputs:
    """Everything a comparison needs, already normalized.

    ``names`` covers players without an outlook, who hold a roster spot but score nothing.
    ``reserve_eligible`` lists players whose status allows a reserve spot.
    ``data_from`` is the Eastern date the game stats and schedules were read.
    """

    mine: TeamRoster
    theirs: TeamRoster
    free_agents: tuple[str, ...]
    outlooks: Mapping[LevelSource, Mapping[str, PlayerOutlook]]
    names: Mapping[str, str]
    reserve_eligible: frozenset[str]
    games: Mapping[tuple[str, int], tuple[date, ...]]
    slots: tuple[str, ...]
    active_limit: int
    reserve_limit: int
    weeks: tuple[int, ...]
    playoff_start: int
    warnings: tuple[str, ...]
    data_from: date
    market: Market
    additional: tuple[TeamRoster, ...] = ()
    priority: tuple[int, ...] = ()


def roster_players(team: TeamRoster) -> tuple[str, ...]:
    """Reserve players included: a manager activates them once they return."""
    return (*team.active, *team.reserve)


def weekly_finishes(inputs: TradeInputs, source: LevelSource) -> dict[str, tuple[Finish, ...]]:
    return {
        player: outlook_weeks(outlook, inputs)
        for player, outlook in inputs.outlooks[source].items()
    }


def outlook_weeks(outlook: PlayerOutlook, inputs: TradeInputs) -> tuple[Finish, ...]:
    return tuple(
        player_week(outlook, inputs.games.get((outlook.team or "", week), ()))
        for week in inputs.weeks
    )


def team_totals(
    team: TeamRoster,
    inputs: TradeInputs,
    source: LevelSource,
    weekly: Mapping[str, Sequence[Finish]],
    futures: Sequence[Future],
    scale: float = 1.0,
) -> Totals:
    """Expected team points for each future and week."""
    outlooks = inputs.outlooks[source]
    roster = [
        (player, outlooks[player], weekly[player])
        for player in roster_players(team)
        if player in outlooks
    ]
    totals = []
    for future in futures:
        by_week = []
        for index, week in enumerate(inputs.weeks):
            players = []
            for player, outlook, finishes in roster:
                base = finishes[index]
                if base.mean == 0 or week in future.absent_weeks[player]:
                    continue
                factor = future.level_factor[player]
                players.append((outlook, Finish(base.mean * factor, base.variance * factor**2)))
            by_week.append(scale * team_week(players, inputs.slots).mean)
        totals.append(by_week)
    return totals


__all__ = (
    "Totals",
    "TradeInputs",
    "outlook_weeks",
    "roster_players",
    "team_totals",
    "weekly_finishes",
)
