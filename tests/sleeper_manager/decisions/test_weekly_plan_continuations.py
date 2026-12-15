"""Prove shared continuation tables match the reference assignment rollout."""

import gc
from datetime import UTC, datetime, timedelta

import pytest

from sleeper_manager.decisions._weekly_plan_continuations import (
    ContinuationRule,
    PreparedContinuationTopology,
)
from sleeper_manager.decisions._weekly_plan_evaluations import (
    assignment_terminal_value,
    enumerate_current_assignments,
)
from sleeper_manager.decisions._weekly_plan_terminal_values import assignment_terminal_values
from sleeper_manager.decisions.lineup import AssignmentCandidate, maximum_weight_assignment
from sleeper_manager.decisions.simulation import Scenario, ScenarioInput, SimulationError
from sleeper_manager.domain.planning import StarterSlot
from sleeper_manager.domain.projection import ProjectionDistribution, ProjectionSnapshot

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


def _input(
    candidate_id: str,
    player_id: str,
    positions: tuple[str, ...],
    slot_indices: tuple[int, ...] | None = None,
    *,
    start: datetime | None = None,
    observations: tuple[tuple[float, float], ...] = ((0.0, 1.0),),
) -> ScenarioInput:
    """Build topology input whose projection values are supplied by scenarios."""

    return ScenarioInput(
        candidate_id=candidate_id,
        player_id=player_id,
        game_id=f"game-{candidate_id}",
        eligible_positions=positions,
        projection=ProjectionSnapshot(
            player_id=player_id,
            game_id=f"game-{candidate_id}",
            available_as_of=NOW,
            model_version="fixture-model",
            input_version="fixture-inputs",
            scoring_policy_version="fixture-scoring",
            distribution=ProjectionDistribution.from_weighted_observations(observations),
            reasons=(),
        ),
        eligible_slot_indices=slot_indices,
        scheduled_start=start,
    )


_SPREAD = ((0.0, 1.0), (20.0, 1.0), (40.0, 1.0))


def _three_game_topology(rule: ContinuationRule) -> PreparedContinuationTopology:
    """Candidate IDs sort opposite to schedule order, so order must come from tipoffs."""

    inputs = tuple(
        _input(candidate_id, "p1", ("PG",), start=NOW + timedelta(days=day), observations=_SPREAD)
        for day, candidate_id in enumerate(("z-first", "m-second", "a-third"), start=1)
    )
    return PreparedContinuationTopology(inputs, (StarterSlot(0, "UTIL"),), rule=rule)


def _counted(topology: PreparedContinuationTopology, *scores: float) -> float:
    values = dict(zip(("z-first", "m-second", "a-third"), scores, strict=True))
    return topology.best_scores_by_allowed_mask(values)[topology.full_slot_mask]


def test_lock_or_wait_keeps_the_first_game_that_beats_waiting() -> None:
    """Waiting is worth 26.67 after the first game and 20 after the second."""

    topology = _three_game_topology(ContinuationRule.LOCK_OR_WAIT)

    assert _counted(topology, 26.0, 20.0, 40.0) == 20.0
    assert _counted(topology, 30.0, 0.0, 40.0) == 30.0
    assert _counted(topology, 10.0, 5.0, 0.0) == 0.0


def test_hindsight_counts_each_players_best_game() -> None:
    """The perfect-information bound may still see every later score."""

    topology = _three_game_topology(ContinuationRule.HINDSIGHT)

    assert _counted(topology, 26.0, 20.0, 40.0) == 40.0
    assert _counted(topology, 10.0, 5.0, 0.0) == 10.0


def test_lock_or_wait_requires_tipoffs_to_order_a_players_games() -> None:
    inputs = (_input("a", "p1", ("PG",)), _input("b", "p1", ("PG",)))

    with pytest.raises(SimulationError, match="tipoff"):
        PreparedContinuationTopology(
            inputs, (StarterSlot(0, "UTIL"),), rule=ContinuationRule.LOCK_OR_WAIT
        )


def test_subset_tables_are_freed_without_the_cycle_collector() -> None:
    """Planning calls this per draw; tables left in a reference cycle exhausted Worker memory."""

    slots = (StarterSlot(2, "G"), StarterSlot(5, "UTIL"), StarterSlot(9, "C"))
    inputs = (
        _input("a-later", "p1", ("PG",), (2, 5)),
        _input("b-later", "p2", ("C",), (5, 9)),
        _input("c-later", "p3", ("PG",), (2, 5)),
    )
    topology = PreparedContinuationTopology(inputs, slots, rule=ContinuationRule.HINDSIGHT)
    requested = {
        group: frozenset(range(1 << len(slots)))
        for group in (frozenset(), frozenset({"p1"}), frozenset({"p2", "p3"}))
    }
    values = {"a-later": 10.0, "b-later": 14.0, "c-later": 9.0}
    gc.collect()
    gc.disable()
    try:
        topology.best_scores_by_excluded_players(values, requested)
        assert gc.collect() == 0
    finally:
        gc.enable()


def test_continuation_table_matches_reference_for_every_allowed_mask() -> None:
    """Match exact solver values across slot masks and excluded current players."""

    slots = (StarterSlot(2, "G"), StarterSlot(5, "UTIL"), StarterSlot(9, "C"))
    inputs = (
        _input("a-later-1", "p1", ("PG",), (2, 5)),
        _input("a-later-2", "p1", ("C",), (5, 9)),
        _input("b-later", "p2", ("C",), (5, 9)),
        _input("c-later", "p3", ("PG",), (2, 5)),
        _input("negative", "p4", ("PG", "C")),
    )
    values = {
        "a-later-1": 10.0,
        "a-later-2": 14.0,
        "b-later": 14.0000000005,
        "c-later": 10.0,
        "negative": -4.0,
    }
    topology = PreparedContinuationTopology(inputs, slots, rule=ContinuationRule.HINDSIGHT)
    exclusion_groups = (
        frozenset(),
        frozenset({"p1"}),
        frozenset({"p2", "p3"}),
    )
    tables = topology.best_scores_by_excluded_players(
        values,
        {group: frozenset(range(1 << len(slots))) for group in exclusion_groups},
    )

    for excluded_players in exclusion_groups:
        table = tables[excluded_players]
        for allowed_mask in range(1 << len(slots)):
            allowed_slots = tuple(
                slot for position, slot in enumerate(slots) if allowed_mask & (1 << position)
            )
            candidates = tuple(
                AssignmentCandidate(
                    candidate_id=item.candidate_id,
                    player_id=item.player_id,
                    score=values[item.candidate_id],
                    eligible_positions=item.eligible_positions,
                    game_id=item.game_id,
                    eligible_slot_indices=item.eligible_slot_indices,
                )
                for item in inputs
                if item.player_id not in excluded_players
            )
            expected = maximum_weight_assignment(
                candidates,
                tuple(slot.position for slot in allowed_slots),
                slot_indices=tuple(slot.index for slot in allowed_slots),
            ).score

            assert table[allowed_mask] == expected


def test_exclusion_tables_do_not_depend_on_group_order() -> None:
    """Branch evaluation must leave cached parent slot states reusable."""

    slots = (StarterSlot(0, "G"), StarterSlot(1, "F"), StarterSlot(2, "UTIL"))
    inputs = (
        _input("a", "p1", ("PG", "SF")),
        _input("b", "p2", ("PG",)),
        _input("c", "p3", ("SF",)),
    )
    values = {"a": 12.0, "b": 11.0, "c": 10.0}
    topology = PreparedContinuationTopology(inputs, slots, rule=ContinuationRule.HINDSIGHT)
    groups = (
        frozenset({"p1", "p2"}),
        frozenset({"p1"}),
        frozenset({"p2"}),
        frozenset(),
    )
    masks = frozenset(range(1 << len(slots)))

    forward = topology.best_scores_by_excluded_players(values, {group: masks for group in groups})
    reverse = topology.best_scores_by_excluded_players(
        values, {group: masks for group in reversed(groups)}
    )

    assert forward == reverse
    assert forward[frozenset()][topology.full_slot_mask] == 33.0
    assert forward[frozenset({"p1", "p2"})][topology.full_slot_mask] == 10.0


def test_shared_terminal_values_match_reference_assignment_rollouts() -> None:
    """Preserve scenario order, future-player exclusion, and active placeholders."""

    slots = (StarterSlot(0, "G"), StarterSlot(1, "UTIL"))
    current = (
        AssignmentCandidate("now-p1@slot-0", "p1", 0.0, ("PG",), eligible_slot_indices=(0,)),
        AssignmentCandidate("now-p1@slot-1", "p1", 0.0, ("PG",), eligible_slot_indices=(1,)),
        AssignmentCandidate("now-p2@slot-1", "p2", 0.0, ("C",), eligible_slot_indices=(1,)),
        AssignmentCandidate(
            "active:now-p3",
            "p3",
            0.0,
            ("PG",),
            eligible_slot_indices=(0, 1),
        ),
    )
    future = (
        _input("later-p1", "p1", ("PG",)),
        _input("later-p2", "p2", ("C",)),
        _input("later-p4", "p4", ("PG", "C")),
    )
    scenarios = (
        Scenario(
            (
                ("now-p1", 11.0),
                ("now-p2", 7.0),
                ("later-p1", 20.0),
                ("later-p2", 8.0),
                ("later-p4", 5.0),
            )
        ),
        Scenario(
            (
                ("now-p1", -2.0),
                ("now-p2", 13.0),
                ("later-p1", 4.0),
                ("later-p2", 18.0),
                ("later-p4", 9.0),
            )
        ),
    )
    assignments = enumerate_current_assignments(
        current,
        slots,
        required_player_ids=frozenset({"p3"}),
    )
    ignored = frozenset({"active:now-p3"})

    actual = assignment_terminal_values(
        assignments,
        candidates=current,
        fixed_assignments=(),
        future_inputs=future,
        open_slots=slots,
        scenarios=scenarios,
        ignored_candidate_ids=ignored,
    )

    for assignment in assignments:
        assert actual[assignment] == assignment_terminal_value(
            assignment,
            candidates=current,
            fixed_assignments=(),
            future_inputs=future,
            open_slots=slots,
            scenarios=scenarios,
            ignored_candidate_ids=ignored,
        )


def _reference_apply_players(topology, players, *, active_slot_mask):  # type: ignore[no-untyped-def]
    """The straightforward dynamic program the optimized planner loop must reproduce."""

    scores = [float("-inf")] * topology._state_count
    codes = [0] * topology._state_count
    scores[0] = 0.0
    for _, edges in players:
        for mask in reversed(topology._submasks[active_slot_mask]):
            if scores[mask] == float("-inf"):
                continue
            for edge in edges:
                if mask & edge.slot_bit:
                    continue
                target = mask | edge.slot_bit
                score = scores[mask] + edge.score
                code = codes[mask] + edge.lexicographic_code
                if score > scores[target] + 1e-9 or (
                    code < codes[target] and abs(score - scores[target]) <= 1e-9
                ):
                    scores[target] = score
                    codes[target] = code
    return scores, codes


def test_optimized_player_application_matches_the_reference_including_ties() -> None:
    """Integer-valued scenarios force many exact ties, so tie-break codes must also match."""
    import random

    generator = random.Random(20261109)
    positions = (("PG",), ("SG",), ("C",), ("PG", "SG"), ("SG", "C"), ("PG", "SG", "C"))
    slots = tuple(
        StarterSlot(index, position)
        for index, position in enumerate(("PG", "SG", "G", "C", "UTIL", "UTIL"))
    )
    for _ in range(25):
        inputs = tuple(
            _input(f"c{player}-{game}", f"p{player}", generator.choice(positions))
            for player in range(generator.randint(3, 9))
            for game in range(generator.randint(1, 3))
        )
        topology = PreparedContinuationTopology(inputs, slots, rule=ContinuationRule.HINDSIGHT)
        values = {item.candidate_id: float(generator.randint(-2, 6)) for item in inputs}
        mask = generator.randrange(1, 1 << len(slots))
        players = topology._scenario_players(values, mask)
        assert topology._apply_players(players, active_slot_mask=mask) == (
            _reference_apply_players(topology, players, active_slot_mask=mask)
        )
