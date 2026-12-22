"""Draw season-long luck once so rosters before and after a trade can share it."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from random import Random

from sleeper_manager.trades.outlook import OutlookSettings


@dataclass(frozen=True, slots=True)
class Future:
    """One way the season could go: how wrong each level is, and who misses which weeks."""

    level_factor: Mapping[str, float]
    absent_weeks: Mapping[str, frozenset[int]]


def draw_futures(
    levels: Mapping[str, float],
    weeks: Sequence[int],
    *,
    count: int,
    seed: int,
    settings: OutlookSettings,
) -> tuple[Future, ...]:
    """Seed each player separately so his luck does not depend on who else is compared.

    Estimates miss by about the same points at every level, so the share shrinks for stars.
    """
    factors: dict[str, list[float]] = {}
    absences: dict[str, list[frozenset[int]]] = {}
    for player, level in levels.items():
        error = settings.level_error_sd / level if level > 0 else 0.0
        random = Random(f"{seed}:{player}")
        factors[player] = [max(random.gauss(1.0, error), 0.0) for _ in range(count)]
        absences[player] = [_absent_weeks(random, weeks, settings) for _ in range(count)]
    return tuple(
        Future(
            {player: factors[player][index] for player in levels},
            {player: absences[player][index] for player in levels},
        )
        for index in range(count)
    )


def _absent_weeks(
    random: Random, weeks: Sequence[int], settings: OutlookSettings
) -> frozenset[int]:
    absent = False
    missed = []
    for week in weeks:
        chance = 1 - settings.absence_end if absent else settings.absence_start
        absent = random.random() < chance
        if absent:
            missed.append(week)
    return frozenset(missed)


__all__ = ("Future", "draw_futures")
