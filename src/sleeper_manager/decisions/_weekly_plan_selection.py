"""Select the advised batch lineup, searching legal moves only for lineups that can matter.

Selection reads values, which never depend on legality. A lineup whose value sits more than the
tie tolerance below every lineup that can be chosen cannot change the scan, so its move search
can be skipped without changing any result.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from sleeper_manager.decisions._weekly_plan_completion import CompletedLineups
from sleeper_manager.decisions._weekly_plan_evaluations import (
    EvaluatedAssignment,
    move_count,
    placement_evaluations,
    select_top_evaluations,
    tie_key,
)
from sleeper_manager.decisions._weekly_plan_models import (
    PlacementEvaluation,
    WeeklyPlanError,
    WeeklyPlanPolicyConfig,
)
from sleeper_manager.decisions._weekly_plan_moves import plan_moves
from sleeper_manager.decisions._weekly_plan_recovery import prove_recovery
from sleeper_manager.decisions.lineup import AssignmentCandidate, AssignmentResult
from sleeper_manager.domain.planning import GameOpportunity, StarterSlot, TeamWeekState
from sleeper_manager.domain.planning_actions import RecoveryObligation

# Recovery may hand the selection down a chain of 1e-6 ties; this covers a thousand of them.
_RECOVERY_REACH = 1e-3


@dataclass(frozen=True, slots=True)
class LineupSelection:
    """Carry the advised lineup first, then its alternative, at their real values."""

    ordered: tuple[EvaluatedAssignment, ...]
    recovery: RecoveryObligation | None
    evaluations: tuple[PlacementEvaluation, ...]


@dataclass(frozen=True, slots=True)
class _Outcome:
    selection: LineupSelection
    contenders: tuple[EvaluatedAssignment, ...]
    chances: Mapping[AssignmentResult, float]


def select_lineups(
    state: TeamWeekState,
    batch: tuple[GameOpportunity, ...],
    open_slots: tuple[StarterSlot, ...],
    batch_candidates: tuple[AssignmentCandidate, ...],
    lineups: CompletedLineups,
    values: Mapping[AssignmentResult, float],
    baseline: float,
    *,
    policy: WeeklyPlanPolicyConfig,
    samples: Mapping[AssignmentResult, tuple[float, ...]] | None,
) -> LineupSelection:
    """Repeat the selection until every lineup that can influence it is verified reachable."""
    key = tie_key(state)
    pool = tuple(
        EvaluatedAssignment(assignment, values[assignment], key(target))
        for assignment, target in lineups.targets.items()
    )
    verified: set[AssignmentResult] = set()
    while True:
        outcome = _choose(
            state, batch, open_slots, batch_candidates, lineups, pool, baseline, policy, samples
        )
        pending = [
            item
            for item in _influencing(pool, outcome, policy, batch_candidates)
            if item.result not in verified
        ]
        if not pending:
            return outcome.selection
        unreachable = set()
        for item in pending:
            verified.add(item.result)
            if not lineups.reachable(item.result):
                unreachable.add(item.result)
        if not unreachable:
            return outcome.selection
        pool = tuple(item for item in pool if item.result not in unreachable)
        if not pool:
            raise WeeklyPlanError("No safe complete lineup remains")


def _choose(
    state: TeamWeekState,
    batch: tuple[GameOpportunity, ...],
    open_slots: tuple[StarterSlot, ...],
    batch_candidates: tuple[AssignmentCandidate, ...],
    lineups: CompletedLineups,
    pool: tuple[EvaluatedAssignment, ...],
    baseline: float,
    policy: WeeklyPlanPolicyConfig,
    samples: Mapping[AssignmentResult, tuple[float, ...]] | None,
) -> _Outcome:
    """Keeping every current starter ranks ``move_gain_threshold`` points ahead of its value."""
    real = {item.result: item for item in pool}
    ranked = tuple(
        replace(
            item, expected_terminal_value=item.expected_terminal_value + policy.move_gain_threshold
        )
        if move_count(lineups.targets[item.result], state) == 0
        else item
        for item in pool
    )
    objective = policy.win_objective
    chances: dict[AssignmentResult, float] = {}
    contenders = ranked
    if objective is not None:
        assert samples is not None
        chances = {item.result: objective.chance(samples[item.result]) for item in ranked}
        best_chance = max(chances.values())
        contenders = tuple(
            item for item in ranked if chances[item.result] >= best_chance - objective.tie_tolerance
        )
    ordered = select_top_evaluations(
        contenders, tie_tolerance=policy.tie_tolerance, selection_limit=2
    )
    if objective is not None and len(ordered) < 2 and len(contenders) < len(ranked):
        ordered = (
            *ordered,
            max(
                (item for item in ranked if item not in contenders),
                key=lambda item: chances[item.result],
            ),
        )
    selected = ordered[0]
    recovery = None
    baseline_target = lineups.targets[selected.result]
    best_count = sum(item.player_id is not None for item in selected.result.assignments)
    recovery_rank: tuple[object, ...] | None = None
    for candidate in contenders:
        if (
            real[candidate.result].expected_terminal_value + 1e-6
            < real[selected.result].expected_terminal_value
        ):
            continue
        count = sum(item.player_id is not None for item in candidate.result.assignments)
        if count < best_count:
            continue
        proof = prove_recovery(state, baseline_target, lineups.targets[candidate.result], batch)
        if proof is not None:
            action_count = len(
                plan_moves(state, proof.attempt_assignments, batch[0].scheduled_start, timedelta(0))
            )
            rank = (-count, action_count, candidate.assignment_tie_key)
            if recovery_rank is None or rank < recovery_rank:
                selected, recovery, best_count = candidate, proof, count
                recovery_rank = rank
    advised = (selected, *(item for item in ordered if item != selected))[:2]
    return _Outcome(
        LineupSelection(
            tuple(real[item.result] for item in advised),
            recovery,
            placement_evaluations(
                batch,
                open_slots,
                batch_candidates,
                pool,
                baseline,
                tie_tolerance=policy.tie_tolerance,
            ),
        ),
        contenders,
        chances,
    )


def _influencing(
    pool: tuple[EvaluatedAssignment, ...],
    outcome: _Outcome,
    policy: WeeklyPlanPolicyConfig,
    batch_candidates: tuple[AssignmentCandidate, ...],
) -> tuple[EvaluatedAssignment, ...]:
    """Name every lineup whose removal could change this outcome."""
    tolerance = policy.tie_tolerance
    results = {item.result for item in outcome.selection.ordered}
    results |= {item.result for item in _leading(outcome.contenders, 2, tolerance)}
    real = {item.result: item.expected_terminal_value for item in pool}
    selected_value = outcome.selection.ordered[0].expected_terminal_value
    results |= {
        item.result
        for item in outcome.contenders
        if real[item.result] >= selected_value - _RECOVERY_REACH
    }
    objective = policy.win_objective
    if objective is not None:
        results |= {item.result for item in outcome.contenders}
        contending = {item.result for item in outcome.contenders}
        others = [result for result in real if result not in contending]
        if others:
            best_other = max(outcome.chances[result] for result in others)
            results |= {result for result in others if outcome.chances[result] >= best_other}
    for candidate in batch_candidates:
        containing = tuple(
            item
            for item in pool
            if any(row.candidate_id == candidate.candidate_id for row in item.result.assignments)
        )
        results |= {item.result for item in _leading(containing, 1, tolerance)}
    return tuple(item for item in pool if item.result in results)


def _leading(
    items: Iterable[EvaluatedAssignment], limit: int, tolerance: float
) -> Sequence[EvaluatedAssignment]:
    """Return the top ``limit`` values and every value chained within tolerance below them."""
    region: list[EvaluatedAssignment] = []
    for item in sorted(items, key=lambda row: row.expected_terminal_value, reverse=True):
        if (
            len(region) >= limit
            and item.expected_terminal_value < region[-1].expected_terminal_value - tolerance
        ):
            break
        region.append(item)
    return region
