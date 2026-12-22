"""Fit the trade analyzer's player settings to one season of game rows."""

from collections.abc import Mapping, Sequence
from math import exp, log, sqrt
from statistics import fmean, variance

from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.outlook import without_absences

_MIN_SPREAD_GAMES = 8
_PRIOR_BOUNDS = (2.0, 100.0)


def fit_spread(players: Sequence[Sequence[float]]) -> tuple[float, float]:
    """Fit ``scale * level ** power`` to game-to-game deviations, weighted by games."""
    points = [
        (log(fmean(games)), log(sqrt(variance(games))), len(games))
        for games in players
        if len(games) >= _MIN_SPREAD_GAMES and fmean(games) > 0 and variance(games) > 0
    ]
    total = sum(weight for _, _, weight in points)
    mean_x = sum(x * weight for x, _, weight in points) / total
    mean_y = sum(y * weight for _, y, weight in points) / total
    power = sum((x - mean_x) * (y - mean_y) * weight for x, y, weight in points) / sum(
        (x - mean_x) ** 2 * weight for x, _, weight in points
    )
    return exp(mean_y - power * mean_x), power


def fit_play_rate(players: Sequence[Sequence[GameRow]]) -> tuple[float, float]:
    """League play rate and how many games it is worth against a player's own record."""
    records = []
    for rows in players:
        kept = without_absences(rows)
        if kept:
            records.append((sum(row.points is not None for row in kept), len(kept)))
    games = sum(count for _, count in records)
    rate = sum(played for played, _ in records) / games
    between = sum(count * (played / count - rate) ** 2 for played, count in records) / games
    sampling = rate * (1 - rate) * len(records) / games
    low, high = _PRIOR_BOUNDS
    if between <= sampling:
        return rate, high
    return rate, min(max(rate * (1 - rate) / (between - sampling) - 1, low), high)


def absence_chances(weeks: Mapping[str, Sequence[bool]]) -> tuple[float, float]:
    """Weekly chances that a playing player goes out, and that an absent one returns."""
    changes = [pair for played in weeks.values() for pair in zip(played, played[1:], strict=False)]
    active = [after for before, after in changes if before]
    absent = [after for before, after in changes if not before]
    return active.count(False) / len(active), absent.count(True) / len(absent)


def level_error_share(errors: Sequence[tuple[float, float, int]]) -> float:
    """Persistent error in a level, as a share of it.

    Each entry is the relative miss, one game's relative spread, and the games behind the
    miss; ordinary game-to-game luck is subtracted so only estimation error remains.
    """
    excess = fmean(miss**2 - spread**2 / games for miss, spread, games in errors)
    return sqrt(max(excess, 0.0))


__all__ = ("absence_chances", "fit_play_rate", "fit_spread", "level_error_share")
