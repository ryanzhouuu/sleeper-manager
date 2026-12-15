"""Hold every legal lock combination as compact rows and build placement objects on demand.

A handful of finals can yield hundreds of thousands of combinations over a few thousand lineups,
so per-combination objects would exceed the Worker's memory limit.
"""

from array import array
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import overload

from sleeper_manager.decisions._weekly_plan_models import WeeklyPlanDecision
from sleeper_manager.decisions.lineup import SlotAssignment
from sleeper_manager.decisions.win_probability import WinObjective
from sleeper_manager.domain.planning import LineupMove, PlannedAssignment

type LockChoices = tuple[tuple[SlotAssignment | None, ...], ...]
type Lineup = tuple[tuple[PlannedAssignment, ...], tuple[LineupMove, ...]]


class _ShiftedScores(Sequence[float]):
    """Share one continuation's samples among placements differing only by locked points."""

    __slots__ = ("_offset", "_samples")

    def __init__(self, offset: float, samples: array[float]) -> None:
        self._offset = offset
        self._samples = samples

    def __len__(self) -> int:
        return len(self._samples)

    def __getitem__(self, index):  # type: ignore[no-untyped-def]
        if isinstance(index, slice):
            return [self._offset + value for value in self._samples[index]]
        return self._offset + self._samples[index]

    def __iter__(self) -> Iterator[float]:
        offset = self._offset
        return (offset + value for value in self._samples)


@dataclass(frozen=True, slots=True)
class CompletedPlacement:
    """Name the exact irreversible player-game/slot choices and the moves preceding them."""

    locks: tuple[SlotAssignment, ...]
    assignments: tuple[PlannedAssignment, ...]
    moves: tuple[LineupMove, ...]
    expected_score: float = 0.0
    terminal_scores: Sequence[float] = ()
    flexibility: frozenset[int] = frozenset()
    upcoming_decision: WeeklyPlanDecision | None = None
    flexibility_proof: Callable[[], frozenset[int]] | None = None
    win_chance: float | None = None

    def proven_flexibility(self) -> frozenset[int]:
        """Defer costly proofs because only tied expected scores ever compare them."""
        return self.flexibility_proof() if self.flexibility_proof else self.flexibility


def placement_value(option: CompletedPlacement, objective: WinObjective | None) -> float:
    """Expected points, or the chance to win when an objective is set."""
    if objective is None:
        return option.expected_score
    if option.win_chance is not None:
        return option.win_chance
    return objective.chance(option.terminal_scores)


class LockTable(Sequence[CompletedPlacement]):
    """Each row stores one choice byte per final (0 is Pass) and an index into shared lineups."""

    __slots__ = ("_choices", "_lineup_ids", "_lineups", "_picks")

    def __init__(self, choices: LockChoices, lineups: list[Lineup]) -> None:
        if any(len(options) > 256 for options in choices):
            raise ValueError("A final has more slot choices than one byte can index")
        self._choices = choices
        self._lineups = lineups
        self._picks = bytearray()
        self._lineup_ids: array[int] = array("i")

    def append(self, picks: Sequence[int], lineup_id: int) -> None:
        self._picks.extend(picks)
        self._lineup_ids.append(lineup_id)

    def locks(self, index: int) -> tuple[SlotAssignment, ...]:
        width = len(self._choices)
        start = index * width
        return tuple(
            choice
            for options, pick in zip(self._choices, self._picks[start : start + width], strict=True)
            if (choice := options[pick]) is not None
        )

    def lineup(self, index: int) -> Lineup:
        return self._lineups[self._lineup_ids[index]]

    def __len__(self) -> int:
        return len(self._lineup_ids)

    @overload
    def __getitem__(self, index: int) -> CompletedPlacement: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[CompletedPlacement, ...]: ...

    def __getitem__(
        self, index: int | slice
    ) -> CompletedPlacement | tuple[CompletedPlacement, ...]:
        if isinstance(index, slice):
            return tuple(self[i] for i in range(len(self))[index])
        position = range(len(self))[index]
        assignments, moves = self.lineup(position)
        return CompletedPlacement(self.locks(position), assignments, moves)


@dataclass(frozen=True, slots=True)
class BoundScores:
    """Per-placement bound totals as compact columns over shared per-key draws."""

    key_ids: array[int]
    locked_scores: array[float]
    expected_scores: array[float]
    win_chances: array[float] | None
    samples: tuple[array[float], ...]
    proofs: tuple[Callable[[], frozenset[int]], ...]


class PlacementBounds(Sequence[CompletedPlacement]):
    """Every legal placement with its bound value; items match the former eager objects."""

    __slots__ = ("_objective", "_scores", "_table")

    def __init__(
        self, table: LockTable, scores: BoundScores, objective: WinObjective | None
    ) -> None:
        self._table = table
        self._scores = scores
        self._objective = objective

    def locks(self, index: int) -> tuple[SlotAssignment, ...]:
        return self._table.locks(index)

    def values(self, objective: WinObjective | None) -> Sequence[float]:
        """Return `placement_value` for every placement without building placements."""
        if objective is None:
            return self._scores.expected_scores
        if objective is self._objective and self._scores.win_chances is not None:
            return self._scores.win_chances
        return array("d", (placement_value(option, objective) for option in self))

    def __len__(self) -> int:
        return len(self._table)

    @overload
    def __getitem__(self, index: int) -> CompletedPlacement: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[CompletedPlacement, ...]: ...

    def __getitem__(
        self, index: int | slice
    ) -> CompletedPlacement | tuple[CompletedPlacement, ...]:
        if isinstance(index, slice):
            return tuple(self[i] for i in range(len(self))[index])
        position = range(len(self))[index]
        scores = self._scores
        key_id = scores.key_ids[position]
        assignments, moves = self._table.lineup(position)
        return CompletedPlacement(
            self._table.locks(position),
            assignments,
            moves,
            scores.expected_scores[position],
            _ShiftedScores(scores.locked_scores[position], scores.samples[key_id]),
            flexibility_proof=scores.proofs[key_id],
            win_chance=None if scores.win_chances is None else scores.win_chances[position],
        )
