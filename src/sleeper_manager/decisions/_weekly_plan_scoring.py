"""Coordinate weekly-plan scoring across projection scenarios.

This module prepares scenarios and delegates concrete assignment evaluation to
the assignment-search helpers before returning the public decision model.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from sleeper_manager.decisions._weekly_plan_completion import executable_completions
from sleeper_manager.decisions._weekly_plan_evaluations import (
    EvaluatedAssignment,
    enumerate_current_assignments,
    move_count,
    observed_assignment_result,
    option,
    placement_evaluations,
    select_top_evaluations,
    tie_key,
)
from sleeper_manager.decisions._weekly_plan_inputs import (
    active_assignment_candidates,
    fixed_assignments,
    future_opportunities,
    next_actionable_batch,
    option_candidates,
    scenario_input,
)
from sleeper_manager.decisions._weekly_plan_models import (
    TerminalValueApproximation,
    WeeklyPlanDecision,
    WeeklyPlanError,
    WeeklyPlanPolicyConfig,
)
from sleeper_manager.decisions._weekly_plan_moves import plan_moves
from sleeper_manager.decisions._weekly_plan_recourse import recourse_terminal_values
from sleeper_manager.decisions._weekly_plan_recovery import prove_recovery
from sleeper_manager.decisions._weekly_plan_samples import PreparedPlanSamples
from sleeper_manager.decisions._weekly_plan_terminal_values import assignment_terminal_values
from sleeper_manager.decisions.lineup import AssignmentCandidate, AssignmentResult
from sleeper_manager.decisions.simulation import (
    Scenario,
    ScenarioInput,
    generate_projection_scenarios,
    stable_scenario_seed,
)
from sleeper_manager.domain.planning import StarterSlot, TeamWeekState


def score_weekly_options(
    state: TeamWeekState,
    *,
    config: WeeklyPlanPolicyConfig | None = None,
    capture_samples: bool = False,
    sampling_inputs: tuple[ScenarioInput, ...] | None = None,
    _samples: PreparedPlanSamples | None = None,
    _compute_bound: bool = True,
) -> WeeklyPlanDecision:
    """Rank current-batch assignments against simulated continuation value.

    A win objective keeps the assignments within its tolerance of the best win chance and ranks
    those by expected points; simulated later Lock/Pass choices still maximize points. Keeping
    every current starter in place ranks ``move_gain_threshold`` points ahead of its value.

    Joint comparison can defer the diagnostic bound until its selected decision is finalized.

    Raises:
        WeeklyPlanError: If the state is blocked or has no actionable opportunity.
    """

    policy_config = config or WeeklyPlanPolicyConfig()
    if state.is_blocked:
        reasons = ", ".join(reason.value for reason in state.blocking_reasons)
        raise WeeklyPlanError(f"Cannot score a blocked team-week state: {reasons}")

    batch = next_actionable_batch(state)
    if batch is None:
        raise WeeklyPlanError("No actionable pre-tipoff opportunity remains")
    batch_start = batch[0].scheduled_start
    future = future_opportunities(state, batch_start)
    fixed_assignment_candidates = fixed_assignments(state.fixed_slots)
    open_slots: tuple[StarterSlot, ...] = tuple(
        slot for slot in state.starter_slots if slot.index in state.open_slot_indices
    )
    active_candidates = active_assignment_candidates(state, open_slots)
    active_candidate_ids = frozenset(candidate.candidate_id for candidate in active_candidates)
    required_active_players = frozenset(candidate.player_id for candidate in active_candidates)
    scenario_inputs = tuple(scenario_input(opportunity) for opportunity in (*batch, *future))
    seed = stable_scenario_seed(
        policy_config.seed,
        league_id=state.league_id,
        week=state.week,
        roster_id=state.roster_id,
    )
    if _samples is not None:
        _samples.validate(
            state,
            policy_config,
            sampling_inputs if sampling_inputs is not None else scenario_inputs,
        )
    scenarios = (
        _samples.outer
        if _samples is not None
        else generate_projection_scenarios(
            sampling_inputs if sampling_inputs is not None else scenario_inputs,
            decision_time=state.decision_time,
            count=policy_config.scenario_count,
            seed=seed,
        )
    )
    future_inputs = tuple(scenario_input(opportunity) for opportunity in future)
    perfect_information_bound = (
        _terminal_value(
            fixed_assignments=fixed_assignment_candidates,
            remaining_inputs=tuple(
                scenario_input(opportunity) for opportunity in (*batch, *future)
            ),
            open_slots=open_slots,
            scenarios=scenarios,
        )
        if _compute_bound
        else 0.0
    )
    batch_candidates = option_candidates(batch, open_slots)
    candidates = batch_candidates + active_candidates
    assignments = enumerate_current_assignments(
        candidates,
        open_slots,
        required_player_ids=required_active_players,
    )
    completions = executable_completions(state, batch, assignments)
    assignments = tuple(completions)
    assignment_tie_key = tie_key(state)
    observed_result = observed_assignment_result(state, open_slots, candidates)
    empty_assignment = AssignmentResult(0.0, ())
    assignments_to_evaluate = (
        assignments
        + ((observed_result,) if observed_result is not None else ())
        + (empty_assignment,)
    )
    postgame_scenarios = (
        _samples.inner
        if _samples is not None
        else generate_projection_scenarios(
            sampling_inputs if sampling_inputs is not None else future_inputs,
            decision_time=state.decision_time,
            count=policy_config.postgame_scenario_count,
            seed=seed ^ 0x504F5354,
        )
    )
    objective = policy_config.win_objective
    samples: dict[AssignmentResult, tuple[float, ...]] | None = (
        {} if capture_samples or objective is not None else None
    )
    terminal_values = recourse_terminal_values(
        assignments_to_evaluate,
        candidates=candidates,
        fixed_assignments=fixed_assignment_candidates,
        future_inputs=future_inputs,
        open_slots=open_slots,
        scenarios=scenarios,
        postgame_scenarios=postgame_scenarios,
        minimum_confidence=policy_config.minimum_lock_in_confidence,
        tie_tolerance=policy_config.tie_tolerance,
        ignored_candidate_ids=active_candidate_ids,
        score_samples=samples,
        waiting_cache=_samples.waiting if _samples is not None else None,
    )
    baseline = terminal_values[empty_assignment]

    def current_terminal_value(assignment: AssignmentResult) -> float:
        """Return the precomputed exact value for one concrete assignment."""

        return terminal_values[assignment]

    evaluated = tuple(
        EvaluatedAssignment(
            assignment,
            current_terminal_value(assignment),
            assignment_tie_key(completions[assignment]),
        )
        for assignment in assignments
    )
    ranked = tuple(
        replace(
            item,
            expected_terminal_value=item.expected_terminal_value
            + policy_config.move_gain_threshold,
        )
        if move_count(completions[item.result], state) == 0
        else item
        for item in evaluated
    )
    contenders = ranked
    if objective is not None:
        assert samples is not None
        chances = {item.result: objective.chance(samples[item.result]) for item in ranked}
        best_chance = max(chances.values())
        contenders = tuple(
            item for item in ranked if chances[item.result] >= best_chance - objective.tie_tolerance
        )
    ordered = select_top_evaluations(
        contenders,
        tie_tolerance=policy_config.tie_tolerance,
        selection_limit=2,
    )
    if objective is not None and len(ordered) < 2 and len(contenders) < len(ranked):
        ordered = (
            *ordered,
            max(
                (item for item in ranked if item not in contenders),
                key=lambda item: chances[item.result],
            ),
        )
    selected_evaluation = ordered[0]
    recovery = None
    baseline_target = completions[selected_evaluation.result]
    best_count = sum(item.player_id is not None for item in selected_evaluation.result.assignments)
    recovery_rank: tuple[object, ...] | None = None
    for candidate in contenders:
        if current_terminal_value(candidate.result) + 1e-6 < current_terminal_value(
            selected_evaluation.result
        ):
            continue
        count = sum(item.player_id is not None for item in candidate.result.assignments)
        if count < best_count:
            continue
        proof = prove_recovery(state, baseline_target, completions[candidate.result], batch)
        if proof is not None:
            action_count = len(
                plan_moves(state, proof.attempt_assignments, batch[0].scheduled_start, timedelta(0))
            )
            rank = (-count, action_count, candidate.assignment_tie_key)
            if recovery_rank is None or rank < recovery_rank:
                selected_evaluation, recovery, best_count = candidate, proof, count
                recovery_rank = rank
    ordered = (
        selected_evaluation,
        *tuple(item for item in ordered if item != selected_evaluation),
    )[:2]
    selected = option(
        completions[selected_evaluation.result],
        current_terminal_value(selected_evaluation.result),
        baseline,
        state,
    )
    if capture_samples and samples is not None:
        selected = replace(selected, scenario_terminal_scores=samples[selected_evaluation.result])
    if recovery is not None:
        selected = replace(selected, recovery_obligations=(recovery,))
    alternative = None
    if len(ordered) > 1:
        alternative_evaluation = ordered[1]
        alternative = option(
            completions[alternative_evaluation.result],
            current_terminal_value(alternative_evaluation.result),
            baseline,
            state,
        )
    evaluations = placement_evaluations(
        batch,
        open_slots,
        batch_candidates,
        evaluated,
        baseline,
        tie_tolerance=policy_config.tie_tolerance,
    )
    observed_value = (
        current_terminal_value(observed_result) if observed_result is not None else baseline
    )
    return WeeklyPlanDecision(
        decision_time=state.decision_time,
        batch_start=batch_start,
        batch_game_ids=tuple(sorted({opportunity.game_id for opportunity in batch})),
        baseline_terminal_value=baseline,
        observed_terminal_value=observed_value,
        selected=selected,
        alternative=alternative,
        scenario_count=policy_config.scenario_count,
        seed=seed,
        approximation=TerminalValueApproximation.POSTGAME_RECOURSE_ROLLOUT,
        evaluations=evaluations,
        perfect_information_bound=perfect_information_bound,
    )


def _terminal_value(
    *,
    fixed_assignments: tuple[AssignmentCandidate, ...],
    remaining_inputs: tuple[ScenarioInput, ...],
    open_slots: tuple[StarterSlot, ...],
    scenarios: tuple[Scenario, ...],
) -> float:
    """Compute the perfect-information terminal-score bound for open slots."""

    empty_assignment = AssignmentResult(0.0, ())
    return assignment_terminal_values(
        (empty_assignment,),
        candidates=(),
        fixed_assignments=fixed_assignments,
        future_inputs=remaining_inputs,
        open_slots=open_slots,
        scenarios=scenarios,
    )[empty_assignment]
