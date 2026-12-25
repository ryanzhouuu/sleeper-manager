"""Total the best legal lineup quickly for many rosters that share the same slots."""

from collections.abc import Iterable, Sequence
from functools import lru_cache

from sleeper_manager.domain.eligibility import eligible_for_slot

type _Seated = tuple[int, ...]


class Lineups:
    """Seat the best scorers first, remembering which position mixes fit the slots.

    A lineup's legality depends only on the slot sets of the players in it, so each mix is
    solved once and shared by every roster and week.
    """

    def __init__(self, slots: Sequence[str]) -> None:
        self._slots = tuple(slots)
        self._next: dict[tuple[_Seated, int], _Seated | None] = {}

    def mask(self, positions: Sequence[str]) -> int:
        """One bit for each slot these positions may fill."""
        return sum(
            1 << index
            for index, slot in enumerate(self._slots)
            if eligible_for_slot(positions, slot)
        )

    def total(self, scores: Iterable[tuple[float, int]]) -> float:
        """Points from the best legal lineup, given each player's score and slot mask."""
        seated: _Seated = ()
        total = 0.0
        for score, mask in sorted(scores, key=_score, reverse=True):
            if score <= 0 or len(seated) == len(self._slots):
                break
            step = (seated, mask)
            if step in self._next:
                grown = self._next[step]
            else:
                grown = self._next[step] = _seat(*step)
            if grown is not None:
                seated = grown
                total += score
        return total


@lru_cache(maxsize=8)
def shared_lineups(slots: tuple[str, ...]) -> Lineups:
    """Keep solved mixes between offers in the same league."""
    return Lineups(slots)


def _score(scored: tuple[float, int]) -> float:
    return scored[0]


def _seat(seated: _Seated, mask: int) -> _Seated | None:
    """The larger mix when every player in it can hold a different slot."""
    mix = tuple(sorted((*seated, mask)))
    holders: dict[int, int] = {}

    def place(index: int, tried: set[int]) -> bool:
        free = mix[index]
        while free:
            slot = free & -free
            free ^= slot
            if slot in tried:
                continue
            tried.add(slot)
            if slot not in holders or place(holders[slot], tried):
                holders[slot] = index
                return True
        return False

    return mix if all(place(index, set()) for index in range(len(mix))) else None


__all__ = ("Lineups", "shared_lineups")
