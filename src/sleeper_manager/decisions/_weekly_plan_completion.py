"""Complete batch placements without scoring or silently removing later starters."""

from datetime import timedelta
from functools import lru_cache

from sleeper_manager.decisions._weekly_plan_inputs import protected_performances
from sleeper_manager.decisions._weekly_plan_models import WeeklyPlanError
from sleeper_manager.decisions._weekly_plan_moves import PreparedMoves
from sleeper_manager.decisions.lineup import (
    AssignmentCandidate,
    AssignmentResult,
    SlotAssignment,
    maximum_weight_assignment,
)
from sleeper_manager.domain.planning import (
    GameOpportunity,
    ObservedStarter,
    PlannedAssignment,
    StarterSlot,
    TeamWeekState,
)


class CompletedLineups:
    """Hold batch lineups that pass every cheap check; move searches run only on request.

    Completion and the cheap checks reject every lineup the move search would refuse up front,
    so only a reachable-looking lineup can later fail its search.
    """

    def __init__(
        self,
        state: TeamWeekState,
        batch: tuple[GameOpportunity, ...],
        assignments: tuple[AssignmentResult, ...],
    ) -> None:
        completion = PreparedCompletion(state)
        self._moves = PreparedMoves(state)
        self._batch_start = batch[0].scheduled_start
        self._reachable: dict[AssignmentResult, bool] = {}
        self.targets: dict[AssignmentResult, tuple[SlotAssignment, ...]] = {}
        for assignment in assignments:
            try:
                target = completion.complete(batch, assignment.assignments)
            except WeeklyPlanError:
                continue
            if self._moves.admits(_view(target), self._batch_start):
                self.targets[assignment] = target
        if not self.targets:
            raise WeeklyPlanError("No safe complete lineup remains")

    def reachable(self, assignment: AssignmentResult) -> bool:
        """Search legal moves to this lineup once, before the batch tips off."""
        if assignment not in self._reachable:
            try:
                self._moves.plan(_view(self.targets[assignment]), self._batch_start, timedelta(0))
            except WeeklyPlanError:
                self._reachable[assignment] = False
            else:
                self._reachable[assignment] = True
        return self._reachable[assignment]


def _view(target: tuple[SlotAssignment, ...]) -> tuple[PlannedAssignment, ...]:
    return tuple(
        PlannedAssignment(item.slot_index, item.slot_position, item.player_id) for item in target
    )


def complete_assignment(
    state: TeamWeekState,
    batch: tuple[GameOpportunity, ...],
    assignment: AssignmentResult,
) -> tuple[SlotAssignment, ...]:
    """Keep batch placements, then retain as many other observed starters as fit.

    Retention matching uses cardinality, not fantasy points. Returned retained
    players have zero score and no game, and must never enter batch simulation.
    Fixed slots remain the caller's responsibility. Raises WeeklyPlanError if
    completion would omit a protected active starter.
    """
    return PreparedCompletion(state).complete(batch, assignment.assignments)


class PreparedCompletion:
    """Complete many placements against one state, deriving its open slots and protections once."""

    def __init__(self, state: TeamWeekState) -> None:
        open_indices = frozenset(state.open_slot_indices)
        self._slots = tuple(
            sorted(
                (slot for slot in state.starter_slots if slot.index in open_indices),
                key=lambda slot: slot.index,
            )
        )
        self._open_starters = tuple(
            starter for starter in state.observed_starters if starter.slot_index in open_indices
        )
        active_players = {item.sleeper_player_id for item in protected_performances(state)}
        self._protected = frozenset(
            starter.player_id
            for starter in self._open_starters
            if starter.player_id in active_players
        )

    def complete(
        self,
        batch: tuple[GameOpportunity, ...],
        placements: tuple[SlotAssignment, ...],
    ) -> tuple[SlotAssignment, ...]:
        """Complete one placement set, as ``complete_assignment`` documents."""
        placed = {item.slot_index: item for item in placements if item.player_id}
        excluded = {item.player_id for item in placed.values()} | {
            item.sleeper_player_id for item in batch
        }
        retained = tuple(
            starter for starter in self._open_starters if starter.player_id not in excluded
        )
        remaining = tuple(slot for slot in self._slots if slot.index not in placed)
        filled = match_retained_starters(retained, remaining)
        completed = tuple(sorted((*placed.values(), *filled), key=lambda item: item.slot_index))
        if not self._protected <= {item.player_id for item in completed}:
            raise WeeklyPlanError("Lineup completion would omit an active starter")
        return completed


# Lock enumeration repeats the same matching often; ~1.7 KB per entry bounds memory.
@lru_cache(maxsize=4096)
def match_retained_starters(
    retained: tuple[ObservedStarter, ...],
    remaining: tuple[StarterSlot, ...],
) -> tuple[SlotAssignment, ...]:
    """Fill the most slots, then change the fewest, then prefer stable slot/player order.

    Among maximum-cardinality matchings, fewest changes equals most starters left in
    place: any vacated own slot could take its owner back without losing a slot.
    A stay bonus below 1/len(remaining) therefore lets the slot-mask solver apply.
    """
    remaining = tuple(sorted(remaining, key=lambda slot: slot.index))
    remaining_indices = tuple(slot.index for slot in remaining)
    observed = {starter.slot_index: starter.player_id for starter in retained}
    if all(index in remaining_indices for index in observed):
        return tuple(
            SlotAssignment(
                slot.index,
                slot.position,
                f"retained:{observed[slot.index]}" if slot.index in observed else None,
                observed.get(slot.index),
                None,
                0.0,
            )
            for slot in remaining
        )
    stay_bonus = 1 / (len(remaining) + 1)
    candidates = []
    for starter in retained:
        stay = (starter.slot_index,) if starter.slot_index in remaining_indices else ()
        moves = tuple(index for index in remaining_indices if index != starter.slot_index)
        for indices, score in ((stay, 1 + stay_bonus), (moves, 1.0)):
            if indices:
                candidates.append(
                    AssignmentCandidate(
                        f"retained:{starter.player_id}",
                        starter.player_id,
                        score,
                        starter.eligible_positions,
                        eligible_slot_indices=indices,
                    )
                )
    matched = maximum_weight_assignment(
        tuple(candidates),
        tuple(slot.position for slot in remaining),
        slot_indices=remaining_indices,
    )
    return tuple(
        SlotAssignment(
            item.slot_index, item.slot_position, item.candidate_id, item.player_id, None, 0.0
        )
        for item in matched.assignments
    )
