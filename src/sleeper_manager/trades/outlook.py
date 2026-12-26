"""Estimate what a player scores per game and how often he plays."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from itertools import groupby
from statistics import fmean
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy, calculate_score_breakdown
from sleeper_manager.integrations.sleeper.game_stats import box_score_line
from sleeper_manager.trades.models import GameRow, PlayerOutlook, game_row

_BONUS_FIELDS = frozenset(
    {"tf", "ff", "bonus_pt_40p", "bonus_pt_50p", "bonus_ast_15p", "bonus_reb_20p"}
)
_EXTRAS_PRIOR_GAMES = 10
_ABSENCE_MISSES = 3


@dataclass(frozen=True, slots=True)
class OutlookSettings:
    """Values fitted by ``backtesting.trade_weeks``.

    ``blend_games`` is where the season average matches the forecast's weight,
    ``level_error_sd`` is in points per game, and the absence chances are weekly.
    ``recent_half_life`` is not fitted: when set, a game's weight in the season average
    halves for every that many games played since.
    """

    blend_games: float
    spread_scale: float
    spread_power: float
    league_play_rate: float
    play_rate_games: float
    level_error_sd: float
    absence_start: float
    absence_end: float
    team_scale: float
    recent_half_life: float | None = None


DEFAULT_SETTINGS = OutlookSettings(
    blend_games=5.0,
    spread_scale=4.011,
    spread_power=0.2688,
    league_play_rate=0.9437,
    play_rate_games=28.7,
    level_error_sd=3.74,
    absence_start=0.0359,
    absence_end=0.2242,
    team_scale=0.937,
)
"""Fitted on 2026-27 weeks 1-9; refit with ``python -m sleeper_manager.backtesting.trade_weeks``."""
RECENT_SETTINGS = replace(DEFAULT_SETTINGS, recent_half_life=8.0)
"""For searches that favor recent games; the last eight carry about half the average."""


class LevelSource(StrEnum):
    BLEND = "blend"
    FORECAST = "forecast"
    SEASON = "season"


@dataclass(frozen=True, slots=True)
class PlayerHistory:
    """A player's games so far; ``extras`` is his ``observed_extras`` average."""

    rows: tuple[GameRow, ...]
    extras: float

    def scores(self) -> list[float]:
        """Points in every game played, oldest first."""
        ordered = sorted(self.rows, key=lambda row: row.played_on)
        return [row.points for row in ordered if row.points is not None]


def forecast_level(stats: Mapping[str, float], policy: ScoringPolicy) -> float:
    """Score a per-game forecast line, whose double-double fields are already chances."""
    return (
        stats.get("pts", 0.0) * policy.points
        + stats.get("reb", 0.0) * policy.rebounds
        + stats.get("ast", 0.0) * policy.assists
        + stats.get("stl", 0.0) * policy.steals
        + stats.get("blk", 0.0) * policy.blocks
        + stats.get("to", 0.0) * policy.turnovers
        + stats.get("tpm", 0.0) * policy.three_pointers_made
        + stats.get("dd", 0.0) * policy.double_double
        + stats.get("td", 0.0) * policy.triple_double
    )


def observed_extras(games: Sequence[Mapping[str, Any]], policy: ScoringPolicy) -> float:
    """Average the scoring a forecast line leaves out, shrunk toward zero for few games."""
    total = 0.0
    for stats in games:
        breakdown = calculate_score_breakdown(box_score_line(stats), policy)
        total += sum(
            part.contribution for part in breakdown.contributions if part.field in _BONUS_FIELDS
        )
    return total / (len(games) + _EXTRAS_PRIOR_GAMES)


def player_level(
    forecast: float | None,
    games: Sequence[float],
    extras: float,
    source: LevelSource,
    settings: OutlookSettings,
) -> float | None:
    """Points per game played, or None when neither source covers the player.

    ``games`` run from oldest to newest.
    """
    projected = None if forecast is None else forecast + extras
    average = _average(games, settings.recent_half_life) if games else None
    if projected is None or average is None:
        return average if projected is None else projected
    if source is LevelSource.FORECAST:
        return projected
    if source is LevelSource.SEASON:
        return average
    weight = len(games) / (len(games) + settings.blend_games)
    return weight * average + (1 - weight) * projected


def _average(games: Sequence[float], half_life: float | None) -> float:
    if half_life is None:
        return sum(games) / len(games)
    weights = [0.5 ** (age / half_life) for age in reversed(range(len(games)))]
    return fmean(games, weights=weights)


def game_spread(level: float, settings: OutlookSettings) -> float:
    """Standard deviation of one game's points."""
    return float(settings.spread_scale * max(level, 0.0) ** settings.spread_power)


def without_absences(rows: Sequence[GameRow]) -> tuple[GameRow, ...]:
    """Drop runs of missed games long enough to be an injury rather than a rest day."""
    kept: list[GameRow] = []
    ordered = sorted(rows, key=lambda row: row.played_on)
    for missed, group in groupby(ordered, key=lambda row: row.points is None):
        run = tuple(group)
        if not missed or len(run) < _ABSENCE_MISSES:
            kept.extend(run)
    return tuple(kept)


def play_rate(rows: Sequence[GameRow], settings: OutlookSettings) -> float:
    """Chance an available player appears in a game, shrunk toward the league rate."""
    kept = without_absences(rows)
    played = sum(row.points is not None for row in kept)
    prior = settings.play_rate_games
    return (played + settings.league_play_rate * prior) / (len(kept) + prior)


def player_outlook(
    player_id: str,
    name: str,
    positions: tuple[str, ...],
    team: str | None,
    history: PlayerHistory,
    forecast: float | None,
    *,
    source: LevelSource,
    settings: OutlookSettings,
    returns_on: date | None = None,
    return_source: str | None = None,
) -> PlayerOutlook | None:
    """One recipe for live analyses and the backtest, so calibration covers what runs."""
    level = player_level(forecast, history.scores(), history.extras, source, settings)
    if level is None:
        return None
    return PlayerOutlook(
        player_id=player_id,
        name=name,
        positions=positions,
        team=team,
        level=level,
        spread=game_spread(level, settings),
        play_rate=play_rate(history.rows, settings),
        returns_on=returns_on,
        return_source=return_source,
    )


__all__ = (
    "DEFAULT_SETTINGS",
    "RECENT_SETTINGS",
    "LevelSource",
    "OutlookSettings",
    "PlayerHistory",
    "forecast_level",
    "game_spread",
    "observed_extras",
    "play_rate",
    "player_level",
    "player_outlook",
    "without_absences",
)


def player_histories(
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


def nba_players(catalog: Mapping[str, Mapping[str, Any]]) -> tuple[str, ...]:
    """Keep players with an NBA team and fantasy positions."""
    return tuple(
        player
        for player, record in catalog.items()
        if record.get("team") and record.get("fantasy_positions")
    )


def free_agent_pool(
    catalog: Mapping[str, Mapping[str, Any]],
    taken: set[str],
    histories: Mapping[str, PlayerHistory],
    forecasts: Mapping[str, float],
    limit: int,
    settings: OutlookSettings = DEFAULT_SETTINGS,
) -> tuple[str, ...]:
    """The best unrostered players, without those ruled out since before the season.

    ESPN lists a return date even for a player who has stepped away from basketball.
    """
    levels = {}
    for player in nba_players(catalog):
        if player in taken:
            continue
        history = histories.get(player, PlayerHistory((), 0.0))
        scores = history.scores()
        injury = catalog[player].get("injury_status")
        if not scores and injury and injury not in {"DTD", "GTD"}:
            continue
        level = player_level(
            forecasts.get(player), scores, history.extras, LevelSource.BLEND, settings
        )
        if level is not None:
            levels[player] = level
    return tuple(sorted(levels, key=lambda player: -levels[player])[:limit])
