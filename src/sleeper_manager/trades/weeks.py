"""Turn player outlooks and the NBA schedule into weekly lock-in estimates."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from functools import lru_cache
from statistics import NormalDist
from zoneinfo import ZoneInfo

from sleeper_manager.decisions.win_probability import (
    GAME_OUTCOME_COUNT,
    Finish,
    starter_finish,
    team_finish,
)
from sleeper_manager.domain.eligibility import eligible_for_slot
from sleeper_manager.domain.nba import GameStatus, ScheduledGame
from sleeper_manager.integrations.nba.mapping import normalize_team
from sleeper_manager.trades.models import PlayerOutlook

FANTASY_ZONE = ZoneInfo("America/New_York")
_UNPLAYED = frozenset({GameStatus.POSTPONED, GameStatus.CANCELED})


def week_start(week: int, *, current_week: int, now: datetime) -> date:
    """Monday of a fantasy week, counted from the week that contains ``now``."""
    today = now.astimezone(FANTASY_ZONE).date()
    return today - timedelta(days=today.weekday()) + timedelta(weeks=week - current_week)


def games_by_week(
    schedules: Mapping[str, Sequence[ScheduledGame]],
    *,
    weeks: Sequence[int],
    current_week: int,
    now: datetime,
) -> dict[tuple[str, int], tuple[date, ...]]:
    """Eastern game dates for each team and week that has any."""
    first = week_start(0, current_week=current_week, now=now)
    wanted = frozenset(weeks)
    found: dict[tuple[str, int], set[date]] = {}
    for team, schedule in schedules.items():
        code = normalize_team(team)
        if code is None:
            raise ValueError("A schedule needs a team")
        for game in schedule:
            if game.status in _UNPLAYED:
                continue
            played_on = game.start_time.astimezone(FANTASY_ZONE).date()
            week = (played_on - first).days // 7
            if week in wanted:
                found.setdefault((code, week), set()).add(played_on)
    return {key: tuple(sorted(dates)) for key, dates in sorted(found.items())}


def player_week(
    outlook: PlayerOutlook, games: Sequence[date], *, level_factor: float = 1.0
) -> Finish:
    """Locked score for one week; a missed game stays in play as a zero.

    ``level_factor`` keeps relative variation fixed, so the week is an exact rescaling.
    """
    remaining = [
        played_on
        for played_on in games
        if outlook.returns_on is None or played_on >= outlook.returns_on
    ]
    if not remaining:
        return Finish(0.0, 0.0)
    outcomes = [
        _game_outcomes(*outlook.game_parameters(day), outlook.play_rate) for day in remaining
    ]
    base = starter_finish(outcomes)
    return Finish(base.mean * level_factor, base.variance * level_factor**2)


def team_week(players: Sequence[tuple[PlayerOutlook, Finish]], slots: Sequence[str]) -> Finish:
    """Total for the best legal lineup by expected score.

    Values belong to players rather than to slots, so seating the best first and letting
    seated players shift slots is optimal.
    """
    lineup = tuple(slots)
    seated: dict[int, int] = {}
    choices = [
        _open_slots(outlook.positions, lineup) if finish.mean > 0 else ()
        for outlook, finish in players
    ]

    def seat(player: int, tried: set[int]) -> bool:
        for slot in choices[player]:
            if slot in tried:
                continue
            tried.add(slot)
            if slot not in seated or seat(seated[slot], tried):
                seated[slot] = player
                return True
        return False

    for player in sorted(range(len(players)), key=lambda index: -players[index][1].mean):
        if len(seated) == len(lineup):
            break
        seat(player, set())
    return team_finish(0.0, [players[index][1] for index in seated.values()])


@lru_cache(maxsize=4096)
def _game_outcomes(level: float, spread: float, play_rate: float) -> tuple[float, ...]:
    missed = round((1 - play_rate) * GAME_OUTCOME_COUNT)
    played = GAME_OUTCOME_COUNT - missed
    normal = NormalDist()
    return (0.0,) * missed + tuple(
        max(level + spread * normal.inv_cdf((index + 0.5) / played), 0.0) for index in range(played)
    )


@lru_cache(maxsize=1024)
def _open_slots(positions: tuple[str, ...], slots: tuple[str, ...]) -> tuple[int, ...]:
    return tuple(index for index, slot in enumerate(slots) if eligible_for_slot(positions, slot))


__all__ = ("FANTASY_ZONE", "games_by_week", "player_week", "team_week", "week_start")
