"""Estimate changes in playing time from teammates' reported game appearances."""

import os
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from statistics import fmean

from sleeper_manager.trades.models import GameRow, PlayerOutlook
from sleeper_manager.trades.outlook import (
    DEFAULT_SETTINGS,
    LevelSource,
    OutlookSettings,
    PlayerHistory,
    game_spread,
)

_RECENT_GAMES = 5
_RECENT_WEIGHT = 0.5
_MAX_TEAMMATES = 3
_PRIOR_GAMES = 6


def roles_enabled() -> bool:
    """Allow an explicit rollback to the unadjusted trade model."""
    return os.environ.get("TRADE_ROLE_ADJUSTMENTS", "1") == "1"


@dataclass(frozen=True, slots=True)
class Teammate:
    """Extra minutes when absent and the absence share already in the minutes estimate."""

    player: str
    extra: float
    share: float


@dataclass(frozen=True, slots=True)
class Rotation:
    """Minutes evidence for one NBA team, independent of league scoring and injury news."""

    team: str
    average: float
    trend: float
    links: tuple[Teammate, ...]


def _weighted(values: list[float]) -> float:
    return (1 - _RECENT_WEIGHT) * fmean(values) + _RECENT_WEIGHT * fmean(values[-_RECENT_GAMES:])


def _link(player: str, pairs: list[tuple[float, float]], previous: float = 0.0) -> Teammate | None:
    """Shrink toward the same pairing last season, or zero, using the smaller group."""
    together = [own for own, other in pairs if other > 0]
    alone = [own for own, other in pairs if other == 0]
    support = min(len(together), len(alone))
    if together and fmean(other for _, other in pairs if other > 0) < 18:
        return None
    difference = fmean(alone) - fmean(together) if support >= 2 else 0.0
    if not previous and abs(difference) < 3:
        return None
    extra = (difference * support + previous * _PRIOR_GAMES) / (support + _PRIOR_GAMES)
    return Teammate(player, extra, _weighted([float(other == 0) for _, other in pairs]))


def rotations(
    rows: Iterable[GameRow],
    previous: Mapping[str, Rotation] | None = None,
) -> dict[str, Rotation]:
    """Use only supplied past games. A missing teammate row is unknown, never a DNP."""
    games: dict[tuple[str, date], dict[str, float]] = defaultdict(dict)
    latest: dict[str, tuple[date, str]] = {}
    for row in rows:
        if row.player_id.startswith("TEAM_"):
            continue
        games[row.team, row.played_on][row.player_id] = row.minutes
        key = row.played_on, row.team
        latest[row.player_id] = max(key, latest.get(row.player_id, key))

    minutes: dict[str, list[float]] = defaultdict(list)
    splits: dict[str, dict[str, list[tuple[float, float]]]] = defaultdict(lambda: defaultdict(list))
    for (team, _), group in sorted(games.items()):
        for player, own in group.items():
            if not own or latest[player][1] != team:
                continue
            minutes[player].append(own)
            for other, value in group.items():
                if player != other and latest[other][1] == team:
                    splits[player][other].append((own, value))

    result = {}
    for player, played in minutes.items():
        if len(played) < _RECENT_GAMES or sum(played) < 60:
            continue
        past = previous.get(player) if previous else None
        prior = (
            {link.player: link.extra for link in past.links}
            if past and past.team == latest[player][1]
            else {}
        )
        links = [
            link
            for other, pairs in splits[player].items()
            if len(pairs) >= 0.75 * len(played)
            and (link := _link(other, pairs, prior.get(other, 0.0)))
        ]
        links.sort(key=lambda link: (-abs(link.extra), link.player))
        average = fmean(played)
        result[player] = Rotation(
            latest[player][1], average, _weighted(played) - average, tuple(links[:_MAX_TEAMMATES])
        )
    return result


def adjust_role(
    outlook: PlayerOutlook,
    history: PlayerHistory,
    rotation: Rotation | None,
    teams: Mapping[str, str | None],
    returns: Mapping[str, date],
    source: LevelSource = LevelSource.BLEND,
    settings: OutlookSettings = DEFAULT_SETTINGS,
) -> PlayerOutlook:
    """Adjust only observed production. Keep the independent forecast estimate intact.

    A level that already favors recent games skips the recent-minutes trend.
    """
    if rotation is None or rotation.team != outlook.team or source is LevelSource.FORECAST:
        return outlook
    scores = [r.points for r in history.rows if r.team == outlook.team and r.points is not None]
    if not scores or outlook.level <= 0:
        return outlook
    rate = max(0.0, fmean(scores) / rotation.average)
    if source is LevelSource.BLEND:
        rate *= len(scores) / (len(scores) + settings.blend_games)
    links = [link for link in rotation.links if teams.get(link.player) == outlook.team]
    boundaries = sorted({returns[link.player] for link in links if link.player in returns})

    def parameters(until: date | None) -> tuple[float, float]:
        """Center each split on historical exposure to avoid counting the same boost twice."""
        shift = rotation.trend if settings.recent_half_life is None else 0.0
        for link in links:
            absent = until is not None and returns.get(link.player, date.min) >= until
            shift += link.extra * (float(absent) - link.share)
        limit = min(10.0, rotation.average * 0.5)
        level = max(0.0, outlook.level + rate * max(-limit, min(shift, limit)))
        return level, game_spread(level, settings)

    level, spread = parameters(None)
    return replace(
        outlook,
        level=level,
        spread=spread,
        temporary_levels=tuple((day, *parameters(day)) for day in boundaries),
    )
