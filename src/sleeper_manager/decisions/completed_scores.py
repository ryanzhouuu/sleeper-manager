"""Joint completed-score acceptance with executable pre-lock lineups and shared continuations."""

from array import array
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache, partial

from sleeper_manager.decisions._completed_bounds import BoundKey, placement_bound_scores
from sleeper_manager.decisions._completed_placements import (
    BoundScores,
    CompletedPlacement,
    Lineup,
    LockChoices,
    LockTable,
    PlacementBounds,
    _ShiftedScores,
    placement_value,
)
from sleeper_manager.decisions._lock_flexibility import future_player_sets
from sleeper_manager.decisions._weekly_plan_completion import PreparedCompletion
from sleeper_manager.decisions._weekly_plan_inputs import (
    fixed_assignments,
    future_opportunities,
    scenario_input,
)
from sleeper_manager.decisions._weekly_plan_models import WeeklyPlanError
from sleeper_manager.decisions._weekly_plan_moves import PreparedMoves
from sleeper_manager.decisions.lineup import SlotAssignment
from sleeper_manager.decisions.simulation import generate_projection_scenarios, stable_scenario_seed
from sleeper_manager.decisions.win_probability import WinObjective
from sleeper_manager.domain.eligibility import eligible_for_slot
from sleeper_manager.domain.planning import (
    GameOpportunity,
    PlannedAssignment,
    TeamWeekState,
)

__all__ = (
    "CompletedPlacement",
    "CompletedScoreComparison",
    "PlacementBounds",
    "compare_completed_scores",
    "completed_placement_bounds",
    "executable_lock_placements",
    "placement_value",
    "select_completed_placement",
    "usable_completed_games",
)


@dataclass(frozen=True, slots=True)
class CompletedScoreComparison:
    """Expose a joint selection, its all-pass baseline, and each placement value still needed."""

    selected: CompletedPlacement
    baseline: CompletedPlacement
    alternatives: tuple[CompletedPlacement, ...]


def usable_completed_games(state: TeamWeekState) -> tuple[GameOpportunity, ...]:
    """Exclude expired, passed, benched, and already accepted player-games."""
    passed = {(row.player_id, row.game_id) for row in state.passed_opportunities}
    locked = {row.player_id for row in state.fixed_slots}
    starters = {row.player_id for row in state.observed_starters}
    return tuple(
        sorted(
            (
                game
                for game in state.completed_opportunities
                if game.sleeper_player_id in starters - locked
                and game.rostered_at_tipoff is True
                and game.eligible_slot_indices
                and (game.sleeper_player_id, game.game_id) not in passed
                and not any(
                    later.sleeper_player_id == game.sleeper_player_id
                    and later.game_id != game.game_id
                    and game.scheduled_start < later.scheduled_start <= state.decision_time
                    for later in state.opportunities
                )
            ),
            key=lambda game: (game.sleeper_player_id, game.game_id),
        )
    )


def executable_lock_placements(
    state: TeamWeekState, games: tuple[GameOpportunity, ...]
) -> tuple[CompletedPlacement, ...]:
    """Enumerate every reachable lock combination, pruning slot/player collisions early."""
    return tuple(_lock_table(state, games))


def _lock_table(state: TeamWeekState, games: tuple[GameOpportunity, ...]) -> LockTable:
    slots = tuple(slot for slot in state.starter_slots if slot.index in state.open_slot_indices)
    choices: LockChoices = tuple(
        (
            None,
            *(
                SlotAssignment(
                    slot.index,
                    slot.position,
                    f"completed:{game.sleeper_player_id}:{game.game_id}",
                    game.sleeper_player_id,
                    game.game_id,
                    game.completed_fantasy_score or 0.0,
                )
                for slot in slots
                if slot.index in game.eligible_slot_indices
                and eligible_for_slot(game.eligible_positions, slot.position)
            ),
        )
        for game in games
    )
    completion = PreparedCompletion(state)
    planner = PreparedMoves(state)
    deadline = state.decision_time + timedelta(days=7)
    fixed_rows = tuple(
        (row.slot_index, row.slot_position, row.player_id) for row in state.fixed_slots
    )
    lineups: list[Lineup] = []
    lineup_ids: dict[tuple[tuple[int, str, str | None], ...], int | None] = {}
    table = LockTable(choices, lineups)
    for picks in _compatible_choices(choices):
        locks = _picked_locks(choices, picks)
        try:
            target = completion.complete((), locks)
        except WeeklyPlanError:
            continue
        rows = tuple(
            sorted(
                (
                    *((row.slot_index, row.slot_position, row.player_id) for row in target),
                    *fixed_rows,
                ),
                key=lambda row: row[0],
            )
        )
        if rows not in lineup_ids:
            view = tuple(PlannedAssignment(*row) for row in rows)
            try:
                lineups.append((view, planner.plan(view, deadline, timedelta(0))))
                lineup_ids[rows] = len(lineups) - 1
            except WeeklyPlanError:
                lineup_ids[rows] = None
        lineup_id = lineup_ids[rows]
        if lineup_id is not None:
            table.append(picks, lineup_id)
    if not table:
        raise WeeklyPlanError("No executable completed-score placement")
    return table


def _picked_locks(choices: LockChoices, picks: tuple[int, ...]) -> tuple[SlotAssignment, ...]:
    return tuple(
        choice
        for options, pick in zip(choices, picks, strict=True)
        if (choice := options[pick]) is not None
    )


def _compatible_locks(choices: LockChoices) -> Iterator[tuple[SlotAssignment, ...]]:
    return (_picked_locks(choices, picks) for picks in _compatible_choices(choices))


def _compatible_choices(choices: LockChoices) -> Iterator[tuple[int, ...]]:
    """Preserve Cartesian-product order while abandoning only infeasible partial placements."""

    def visit(
        index: int,
        occupied: frozenset[int],
        players: frozenset[str | None],
        picks: tuple[int, ...],
    ) -> Iterator[tuple[int, ...]]:
        if index == len(choices):
            yield picks
            return
        for pick, choice in enumerate(choices[index]):
            if choice is None:
                yield from visit(index + 1, occupied, players, (*picks, pick))
            elif choice.slot_index not in occupied and choice.player_id not in players:
                yield from visit(
                    index + 1,
                    occupied | {choice.slot_index},
                    players | {choice.player_id},
                    (*picks, pick),
                )

    yield from visit(0, frozenset(), frozenset(), ())


def completed_placement_bounds(
    state: TeamWeekState,
    *,
    scenario_count: int = 128,
    seed: int = 0,
    objective: WinObjective | None = None,
) -> PlacementBounds:
    """Value every joint lock from visible scores and independent future draws.

    Totals bound the coordinated continuation on the same draws: it resolves the next batch,
    then plays lock-or-wait, so only next-batch games are foreseen here. With an objective,
    each win chance is therefore an upper bound.
    """
    if state.is_blocked:
        raise WeeklyPlanError("Cannot compare completed scores from a blocked snapshot")
    table = _lock_table(state, usable_completed_games(state))
    slots = tuple(slot for slot in state.starter_slots if slot.index in state.open_slot_indices)
    future = future_opportunities(state, state.decision_time)
    inputs = tuple(scenario_input(game) for game in future)
    scenarios = generate_projection_scenarios(
        inputs,
        decision_time=state.decision_time,
        count=scenario_count,
        seed=stable_scenario_seed(
            seed,
            league_id=state.league_id,
            week=state.week,
            roster_id=state.roster_id,
        ),
    )
    full_mask = (1 << len(slots)) - 1
    bits = {slot.index: 1 << i for i, slot in enumerate(slots)}
    fixed_score = sum(item.score for item in fixed_assignments(state.fixed_slots))
    key_index: dict[BoundKey, int] = {}
    key_ids: array[int] = array("i")
    locked_scores: array[float] = array("d")
    for index in range(len(table)):
        locks = table.locks(index)
        key = (
            frozenset(item.player_id for item in locks if item.player_id is not None),
            full_mask & ~sum(bits[item.slot_index] for item in locks),
        )
        key_ids.append(key_index.setdefault(key, len(key_index)))
        locked_scores.append(fixed_score + sum(item.score for item in locks))
    keys = tuple(key_index)
    scores = placement_bound_scores(future, inputs, slots, keys, scenarios)
    samples = tuple(scores[key] for key in keys)
    prove_flexibility = lru_cache(maxsize=16)(
        lambda excluded, mask: future_player_sets(inputs, slots, excluded=excluded, slot_mask=mask)
    )
    expected_scores: array[float] = array("d")
    win_chances: array[float] | None = None if objective is None else array("d")
    values: dict[tuple[int, float], tuple[float, float]] = {}
    for key_id, locked_score in zip(key_ids, locked_scores, strict=True):
        if (key_id, locked_score) not in values:
            totals = _ShiftedScores(locked_score, samples[key_id])
            values[(key_id, locked_score)] = (
                round(sum(totals) / len(samples[key_id]), 6),
                0.0 if objective is None else objective.chance(totals),
            )
        expected, chance = values[(key_id, locked_score)]
        expected_scores.append(expected)
        if win_chances is not None:
            win_chances.append(chance)
    return PlacementBounds(
        table,
        BoundScores(
            key_ids,
            locked_scores,
            expected_scores,
            win_chances,
            samples,
            tuple(partial(prove_flexibility, *key) for key in keys),
        ),
        objective,
    )


def compare_completed_scores(
    state: TeamWeekState,
    *,
    scenario_count: int = 128,
    seed: int = 0,
    tie_tolerance: float = 0.01,
    minimum_confidence: float = 0.0,
    objective: WinObjective | None = None,
) -> CompletedScoreComparison:
    """Select among every bound at once, building one object per placement.

    Planning prunes the bounds by continuation instead; this exhaustive selection is the
    reference that pruning must reproduce.
    """
    bounds = completed_placement_bounds(
        state, scenario_count=scenario_count, seed=seed, objective=objective
    )
    return select_completed_placement(tuple(bounds), tie_tolerance, minimum_confidence, objective)


def select_completed_placement(
    options: tuple[CompletedPlacement, ...],
    tie_tolerance: float,
    minimum_confidence: float,
    objective: WinObjective | None = None,
) -> CompletedScoreComparison:
    """Apply identical confidence, flexibility, and movement preferences to paired continuations.

    An objective first keeps the placements within its tolerance of the best win chance; the
    usual expected-point rules then choose among them. Confidence stays a per-draw point
    comparison, which ranks draws exactly as win chance does.
    """
    evaluated = list(options)
    baseline = next(item for item in evaluated if not item.locks)
    opposing: dict[tuple[str | None, str | None], CompletedPlacement] = {}
    confidences: dict[tuple[int, str | None, str | None], float] = {}

    def lock_confidence(choice: CompletedPlacement, lock: SlotAssignment) -> float:
        """Preserve the first best opposing action and reuse identical paired samples."""
        key = lock.player_id, lock.game_id
        if key not in opposing:
            opposing[key] = max(
                (
                    row
                    for row in evaluated
                    if not any((item.player_id, item.game_id) == key for item in row.locks)
                ),
                key=lambda row: placement_value(row, objective),
            )
        sample_key = id(choice.terminal_scores), *key
        if sample_key not in confidences:
            confidences[sample_key] = _lock_confidence(choice, opposing[key], tie_tolerance)
        return confidences[sample_key]

    def admissible(item: CompletedPlacement) -> bool:
        if minimum_confidence <= 0 or not item.locks:
            return True
        confidence = sum(
            a > b + tie_tolerance
            for a, b in zip(item.terminal_scores, baseline.terminal_scores, strict=True)
        ) / len(item.terminal_scores)
        return confidence >= minimum_confidence and all(
            lock_confidence(item, lock) >= minimum_confidence for lock in item.locks
        )

    candidates = [item for item in evaluated if admissible(item)]
    if objective is not None:
        best = max(placement_value(item, objective) for item in candidates)
        candidates = [
            item
            for item in candidates
            if placement_value(item, objective) >= best - objective.tie_tolerance
        ]
    selected = (
        baseline
        if any(item is baseline for item in candidates)
        else max(candidates, key=lambda item: item.expected_score)
    )
    for item in candidates:
        if item.expected_score > selected.expected_score + tie_tolerance:
            selected = item
        elif (
            item.locks
            and selected.locks
            and abs(item.expected_score - selected.expected_score) <= tie_tolerance
        ):
            flexibility = item.proven_flexibility()
            selected_flexibility = selected.proven_flexibility()
            verified = bool(flexibility and selected_flexibility)
            if (verified and flexibility > selected_flexibility) or (
                not (verified and selected_flexibility > flexibility)
                and (len(item.moves), tuple((row.player_id, row.slot_index) for row in item.locks))
                < (
                    len(selected.moves),
                    tuple((row.player_id, row.slot_index) for row in selected.locks),
                )
            ):
                selected = item
    return CompletedScoreComparison(selected, baseline, tuple(evaluated))


def _lock_confidence(
    choice: CompletedPlacement,
    other: CompletedPlacement,
    tolerance: float,
) -> float:
    """Qualify each joint lock against the best legal continuation without that player-game."""
    return sum(
        a > b + tolerance
        for a, b in zip(choice.terminal_scores, other.terminal_scores, strict=True)
    ) / len(choice.terminal_scores)
