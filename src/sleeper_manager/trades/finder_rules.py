"""Which offers a search may show, decided on the tenths that users see."""

from collections.abc import Collection, Mapping, Sequence
from typing import Literal

type Tier = Literal["strong", "good"]


def tenths(shown: float) -> int:
    """A number already rounded to one decimal, as an exact integer."""
    return round(shown * 10)


def fit(mine: int, theirs: int) -> Tier | None:
    """Label two weekly changes in tenths; through one point either way is breaking even."""
    low, high = sorted((mine, theirs))
    if low < -10 or high <= 10:
        return None
    return "strong" if low > 10 else "good"


def parity(mine: int, theirs: int) -> tuple[bool, float]:
    """Whether two package totals are close enough, and how far into the 10-25% penalty band."""
    top, gap = max(mine, theirs), abs(mine - theirs)
    if min(mine, theirs) <= 0 or 100 * gap > 25 * top:
        return False, 0.0
    return True, max(0, 100 * gap - 10 * top) / (15 * top)


def acceptable_drops(
    give: Collection[str],
    get: Collection[str],
    untouchable: Collection[str],
    mine: Collection[str],
    theirs: Collection[str],
) -> bool:
    """An even swap may drop nobody; no swap may drop an untouchable player or an arrival."""
    if len(give) == len(get):
        return not mine and not theirs
    return not ({*mine} & {*get, *untouchable} or {*theirs} & {*give, *untouchable})


def package_total(players: Sequence[str], values: Mapping[str, float | None]) -> int | None:
    """Sum displayed values in tenths; one missing price leaves the package unpriced."""
    total = 0
    for player in players:
        value = values.get(player)
        if value is None:
            return None
        total += tenths(value)
    return total


__all__ = ("Tier", "acceptable_drops", "fit", "package_total", "parity", "tenths")
