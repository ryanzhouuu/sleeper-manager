"""Evaluate exact weekly-plan continuations with shared slot-mask tables.

The public planner retains concrete assignments for policy ties and move
generation. This module compresses only their terminal-score calculation and
keeps the generic assignment solver as an independent reference oracle.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from functools import lru_cache

from sleeper_manager.decisions._lock_or_wait import WaitingValueCache, counted_game
from sleeper_manager.decisions.lineup import (
    AssignmentCandidate,
    candidate_eligible_for_slot,
)
from sleeper_manager.decisions.simulation import ScenarioInput, SimulationError
from sleeper_manager.domain.planning import StarterSlot

_TIE_TOLERANCE = 1e-9


class ContinuationRule(StrEnum):
    """Choose which of a player's remaining games counts in each sampled week.

    Lock-or-wait keeps the first game that meets the projected value of waiting, else the last.
    Batch foresight also lets a player whose next game tips off at ``foresight_start`` count the
    better of that game and lock-or-wait on the rest, bounding a planner that resolves that batch
    before playing lock-or-wait. Hindsight counts the best game. Slot assignment across players
    still sees the counted scores.
    """

    HINDSIGHT = "hindsight"
    BATCH_FORESIGHT = "batch_foresight"
    LOCK_OR_WAIT = "lock_or_wait"


@dataclass(frozen=True, slots=True)
class _CandidateEdge:
    """Retain one future candidate's stable identity and eligible slot position."""

    position: int
    candidate_id: str
    score: float = 0.0
    slot_bit: int = 0


@dataclass(frozen=True, slots=True)
class _PositionCandidates:
    """Group one player's mutually exclusive candidates for a starter slot.

    Under lock-or-wait, candidates are in tipoff order and ``waiting_values[k]`` is the
    projected value of passing game ``k``.
    """

    position: int
    candidate_ids: tuple[str, ...]
    waiting_values: tuple[float, ...] = ()
    next_game_foreseen: bool = False


class PreparedContinuationTopology:
    """Reuse fixed future eligibility topology across sampled score scenarios."""

    def __init__(
        self,
        inputs: Sequence[ScenarioInput],
        open_slots: tuple[StarterSlot, ...],
        *,
        rule: ContinuationRule,
        waiting_cache: WaitingValueCache | None = None,
        foresight_start: datetime | None = None,
    ) -> None:
        """Prepare stable player edges once per decision."""

        records = tuple(inputs)
        if (rule is ContinuationRule.BATCH_FORESIGHT) != (foresight_start is not None):
            raise SimulationError("Only batch foresight takes a foresight tipoff")
        self._rule = rule
        self._foresight_start = foresight_start
        self._waiting = WaitingValueCache() if waiting_cache is None else waiting_cache
        records_by_id = {record.candidate_id: record for record in records}
        candidate_ids = tuple(record.candidate_id for record in records)
        if len(set(candidate_ids)) != len(candidate_ids):
            raise SimulationError("Continuation inputs require unique candidate IDs")
        slot_indices = tuple(slot.index for slot in open_slots)
        if len(set(slot_indices)) != len(slot_indices):
            raise SimulationError("Continuation slots require unique indices")

        candidates = tuple(
            AssignmentCandidate(
                candidate_id=record.candidate_id,
                player_id=record.player_id,
                score=0.0,
                eligible_positions=record.eligible_positions,
                game_id=record.game_id,
                eligible_slot_indices=record.eligible_slot_indices,
            )
            for record in records
        )
        edges_by_player: dict[str, list[_CandidateEdge]] = {}
        for position, slot in enumerate(open_slots):
            for candidate in sorted(candidates, key=lambda item: item.candidate_id):
                if candidate_eligible_for_slot(
                    candidate,
                    slot_index=slot.index,
                    slot_position=slot.position,
                ):
                    edges_by_player.setdefault(candidate.player_id, []).append(
                        _CandidateEdge(position, candidate.candidate_id)
                    )

        players: list[tuple[str, tuple[_PositionCandidates, ...]]] = []
        for player_id, edges in sorted(edges_by_player.items()):
            candidate_ids_by_position: dict[int, list[str]] = {}
            for edge in sorted(edges, key=lambda item: (item.position, item.candidate_id)):
                candidate_ids_by_position.setdefault(edge.position, []).append(edge.candidate_id)
            players.append(
                (
                    player_id,
                    tuple(
                        self._position_candidates(position, candidate_ids, records_by_id)
                        for position, candidate_ids in sorted(candidate_ids_by_position.items())
                    ),
                )
            )
        self._players = tuple(players)
        self._player_ids = frozenset(player_id for player_id, _ in self._players)
        sorted_candidate_ids = tuple(sorted(candidate_ids))
        self._candidate_ranks = {
            candidate_id: index + 1 for index, candidate_id in enumerate(sorted_candidate_ids)
        }
        self._state_count = 1 << len(open_slots)

    def _position_candidates(
        self,
        position: int,
        candidate_ids: Sequence[str],
        records_by_id: Mapping[str, ScenarioInput],
    ) -> _PositionCandidates:
        """Order a player's games by tipoff and price waiting when only one may be kept."""

        if self._rule is ContinuationRule.HINDSIGHT or len(candidate_ids) == 1:
            return _PositionCandidates(position, tuple(candidate_ids))
        records = tuple(records_by_id[candidate_id] for candidate_id in candidate_ids)
        timed = tuple(
            (record.scheduled_start, record.candidate_id, record)
            for record in records
            if record.scheduled_start is not None
        )
        if len(timed) != len(records):
            raise SimulationError(
                f"Lock-or-wait needs each game's tipoff to order player {records[0].player_id}"
            )
        ordered = tuple(record for *_, record in sorted(timed, key=lambda item: item[:2]))
        return _PositionCandidates(
            position,
            tuple(record.candidate_id for record in ordered),
            self._waiting.values_for(ordered),
            ordered[0].scheduled_start == self._foresight_start,
        )

    @property
    def full_slot_mask(self) -> int:
        """Return the mask containing every prepared starter slot."""

        return self._state_count - 1

    @property
    def player_ids(self) -> frozenset[str]:
        """Return players whose exclusion can change a continuation score."""

        return self._player_ids

    def best_scores_by_allowed_mask(
        self,
        scenario_values: Mapping[str, float],
        *,
        excluded_player_ids: frozenset[str] = frozenset(),
        allowed_masks: frozenset[int] | None = None,
    ) -> tuple[float, ...]:
        """Return exact scores, optionally limiting populated allowed slot masks."""

        requested_masks = (
            frozenset(range(self._state_count)) if allowed_masks is None else allowed_masks
        )
        return self.best_scores_by_excluded_players(
            scenario_values,
            {excluded_player_ids: requested_masks},
        )[excluded_player_ids]

    def best_scores_by_excluded_players(
        self,
        scenario_values: Mapping[str, float],
        allowed_masks_by_exclusion: Mapping[frozenset[str], frozenset[int]],
    ) -> dict[frozenset[str], tuple[float, ...]]:
        """Share invariant-player assignment work across exclusion groups."""

        if not allowed_masks_by_exclusion:
            return {}
        requested_masks = frozenset().union(*allowed_masks_by_exclusion.values())
        if any(mask < 0 or mask >= self._state_count for mask in requested_masks):
            raise SimulationError("Allowed continuation slot mask is out of range")
        active_slot_mask = 0
        for mask in requested_masks:
            active_slot_mask |= mask
        scenario_players = self._scenario_players(scenario_values, active_slot_mask)
        exclusion_groups = tuple(allowed_masks_by_exclusion)
        always_excluded = frozenset.intersection(*exclusion_groups)
        varying_players = frozenset.union(*exclusion_groups) - always_excluded
        invariant_players = tuple(
            player
            for player in scenario_players
            if player[0] not in always_excluded and player[0] not in varying_players
        )
        base_scores = self._apply_players(invariant_players, active_slot_mask=active_slot_mask)
        branching_players = tuple(
            player for player in scenario_players if player[0] in varying_players
        )
        branch_bits = {
            player_id: 1 << index for index, (player_id, _) in enumerate(branching_players)
        }
        branch_states = {0: base_scores}

        def states_for(player_mask: int) -> list[float]:
            """Build one relevant-player subset from its cached ordered parents.

            Iterative so the closure does not reference itself: a self-referencing closure
            forms a cycle that keeps every subset's tables alive until garbage collection.
            """

            missing = []
            while player_mask not in branch_states:
                missing.append(player_mask)
                player_mask ^= 1 << (player_mask.bit_length() - 1)
            for subset in reversed(missing):
                player_bit = 1 << (subset.bit_length() - 1)
                branch_states[subset] = self._apply_players(
                    (branching_players[player_bit.bit_length() - 1],),
                    active_slot_mask=active_slot_mask,
                    initial_scores=branch_states[subset ^ player_bit],
                )
            return branch_states[missing[0] if missing else player_mask]

        results: dict[frozenset[str], tuple[float, ...]] = {}
        for excluded_players, masks in allowed_masks_by_exclusion.items():
            allowed_player_mask = sum(
                bit for player_id, bit in branch_bits.items() if player_id not in excluded_players
            )
            scores = states_for(allowed_player_mask)
            selected = [float("-inf")] * self._state_count
            for mask in masks:
                selected[mask] = round(scores[mask], 6)
            results[excluded_players] = tuple(selected)
        return results

    def _scenario_players(
        self,
        scenario_values: Mapping[str, float],
        active_slot_mask: int,
    ) -> tuple[tuple[str, tuple[_CandidateEdge, ...]], ...]:
        """Choose each player-slot transition's counted game once per scenario."""

        players: list[tuple[str, tuple[_CandidateEdge, ...]]] = []
        for player_id, position_candidates in self._players:
            active_edges: list[_CandidateEdge] = []
            for group in position_candidates:
                if not active_slot_mask & (1 << group.position):
                    continue
                best_candidate_id: str | None = None
                best_candidate_score = float("-inf")
                if group.waiting_values:
                    best_candidate_id, best_candidate_score = counted_game(
                        group.candidate_ids,
                        group.waiting_values,
                        scenario_values,
                        next_game_foreseen=group.next_game_foreseen,
                    )
                else:
                    for candidate_id in group.candidate_ids:
                        candidate_score = scenario_values.get(candidate_id, 0.0)
                        if candidate_score > best_candidate_score + _TIE_TOLERANCE or (
                            abs(candidate_score - best_candidate_score) <= _TIE_TOLERANCE
                            and (
                                best_candidate_id is None
                                or self._candidate_ranks[candidate_id]
                                < self._candidate_ranks[best_candidate_id]
                            )
                        ):
                            best_candidate_id = candidate_id
                            best_candidate_score = candidate_score
                if best_candidate_id is not None:
                    active_edges.append(
                        _CandidateEdge(
                            group.position,
                            best_candidate_id,
                            best_candidate_score,
                            1 << group.position,
                        )
                    )
            if active_edges:
                players.append((player_id, tuple(active_edges)))
        return tuple(players)

    def _apply_players(
        self,
        players: Sequence[tuple[str, tuple[_CandidateEdge, ...]]],
        *,
        active_slot_mask: int,
        initial_scores: list[float] | None = None,
    ) -> list[float]:
        """Apply each player once; each mask holds the best score filling any of its slots.

        This is the planner's hottest loop. Every edge reads the table from before its player,
        so a player fills at most one slot. Tables are monotone in their mask, so an edge that
        cannot add points never improves one and is skipped. Never mutates ``initial_scores``.
        """

        scores = [0.0] * self._state_count if initial_scores is None else initial_scores
        for _, active_edges in players:
            edges = tuple((edge.slot_bit, edge.score) for edge in active_edges if edge.score > 0)
            if not edges:
                continue
            previous = scores
            scores = previous.copy()
            for slot_bit, edge_score in edges:
                for target, source in _slot_transitions(active_slot_mask, slot_bit):
                    candidate_score = previous[source] + edge_score
                    if candidate_score > scores[target]:
                        scores[target] = candidate_score
        return scores


@lru_cache(maxsize=256)
def _slot_transitions(active_slot_mask: int, slot_bit: int) -> tuple[tuple[int, int], ...]:
    """Pair each active mask holding ``slot_bit`` with the mask it extends."""

    pairs = []
    mask = active_slot_mask
    while mask:
        if mask & slot_bit:
            pairs.append((mask, mask ^ slot_bit))
        mask = (mask - 1) & active_slot_mask
    return tuple(pairs)
