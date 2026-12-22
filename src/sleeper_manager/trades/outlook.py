"""Estimate what a player scores per game and how often he plays."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import groupby
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy, calculate_score_breakdown
from sleeper_manager.integrations.sleeper.game_stats import box_score_line
from sleeper_manager.trades.models import GameRow

_BONUS_FIELDS = frozenset(
    {"tf", "ff", "bonus_pt_40p", "bonus_pt_50p", "bonus_ast_15p", "bonus_reb_20p"}
)
_EXTRAS_PRIOR_GAMES = 10
_ABSENCE_MISSES = 3


@dataclass(frozen=True, slots=True)
class OutlookSettings:
    """Values fitted by ``backtesting.trade_weeks``.

    ``blend_games`` is where the season average matches the forecast's weight,
    ``level_error_sd`` is a share of level, and the absence chances are weekly.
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


class LevelSource(StrEnum):
    BLEND = "blend"
    FORECAST = "forecast"
    SEASON = "season"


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
    """Points per game played, or None when neither source covers the player."""
    projected = None if forecast is None else forecast + extras
    average = sum(games) / len(games) if games else None
    if projected is None or average is None:
        return average if projected is None else projected
    if source is LevelSource.FORECAST:
        return projected
    if source is LevelSource.SEASON:
        return average
    weight = len(games) / (len(games) + settings.blend_games)
    return weight * average + (1 - weight) * projected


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


__all__ = (
    "LevelSource",
    "OutlookSettings",
    "forecast_level",
    "game_spread",
    "observed_extras",
    "play_rate",
    "player_level",
    "without_absences",
)
