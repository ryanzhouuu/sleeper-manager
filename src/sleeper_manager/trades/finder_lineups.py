"""Score many rosters quickly by the same best legal lineup the analyzer uses."""

from collections.abc import Sequence
from statistics import fmean

from sleeper_manager.domain.eligibility import eligible_for_slot
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.futures import Future
from sleeper_manager.trades.outlook import LevelSource

type _Seated = tuple[int, ...]


class LineupEstimator:
    """Seat the best scorers first, remembering which position mixes fit the slots.

    A lineup's legality depends only on the slot sets of the players in it, so each mix is
    solved once and shared by every roster and week.
    """

    def __init__(self, inputs: FinderInputs, futures: Sequence[Future] = ()) -> None:
        """Without futures every player hits his projection and never misses a week."""
        slots = inputs.league.slots
        self._size = len(slots)
        self._masks = {
            player: sum(
                1 << index
                for index, slot in enumerate(slots)
                if eligible_for_slot(outlook.positions, slot)
            )
            for player, outlook in inputs.league.outlooks[LevelSource.BLEND].items()
        }
        blend = inputs.weekly[LevelSource.BLEND]
        projected = [
            {player: finishes[index].mean for player, finishes in blend.items()}
            for index in range(len(inputs.league.weeks))
        ]
        self._weeks = (
            projected
            if not futures
            else [
                {
                    player: 0.0
                    if week in future.absent_weeks[player]
                    else mean * future.level_factor[player]
                    for player, mean in means.items()
                    if player in future.level_factor
                }
                for future in futures
                for week, means in zip(inputs.league.weeks, projected, strict=True)
            ]
        )
        self._next: dict[tuple[_Seated, int], _Seated | None] = {}

    def weekly_average(self, players: Sequence[str]) -> float:
        known = [player for player in players if player in self._weeks[0]]
        return fmean(self._total(known, means) for means in self._weeks)

    def _total(self, players: list[str], means: dict[str, float]) -> float:
        seated: _Seated = ()
        total = 0.0
        for player in sorted(players, key=means.__getitem__, reverse=True):
            mean = means[player]
            if mean <= 0 or len(seated) == self._size:
                break
            step = (seated, self._masks[player])
            if step in self._next:
                grown = self._next[step]
            else:
                grown = self._next[step] = _seat(*step)
            if grown is not None:
                seated = grown
                total += mean
        return total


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


__all__ = ("LineupEstimator",)
