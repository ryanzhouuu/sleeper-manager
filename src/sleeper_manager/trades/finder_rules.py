"""Which offers a search may show, decided on the tenths that users see."""

from collections.abc import Mapping, Sequence
from typing import Literal

type Tier = Literal["strong", "good", "possible"]


def tenths(shown: float) -> int:
    """A number already rounded to one decimal, as an exact integer."""
    return round(shown * 10)


def fit(mine: int, theirs: int, both_help: bool) -> Tier | None:
    """Label two weekly changes in tenths; through one point either way is breaking even."""
    low, high = sorted((mine, theirs))
    if low < -10 or high <= 10:
        return None
    if low <= 10:
        return "possible"
    return "strong" if both_help else "good"


def parity(mine: int, theirs: int) -> tuple[bool, float]:
    """Whether two package totals are close enough, and how far into the 10-25% penalty band."""
    top, gap = max(mine, theirs), abs(mine - theirs)
    if min(mine, theirs) <= 0 or 100 * gap > 25 * top:
        return False, 0.0
    return True, max(0, 100 * gap - 10 * top) / (15 * top)


def package_total(players: Sequence[str], values: Mapping[str, float | None]) -> int | None:
    """Sum displayed values in tenths; one missing price leaves the package unpriced."""
    total = 0
    for player in players:
        value = values.get(player)
        if value is None:
            return None
        total += tenths(value)
    return total


__all__ = ("Tier", "fit", "package_total", "parity", "tenths")
