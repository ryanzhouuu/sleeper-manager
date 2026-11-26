"""Bound each completed-score placement's coordinated continuation on shared draws."""

from array import array
from collections.abc import Sequence
from datetime import datetime

from sleeper_manager.decisions._lock_or_wait import WaitingValueCache
from sleeper_manager.decisions._weekly_plan_continuations import (
    ContinuationRule,
    PreparedContinuationTopology,
)
from sleeper_manager.decisions.simulation import Scenario, ScenarioInput
from sleeper_manager.domain.planning import GameOpportunity, StarterSlot

BoundKey = tuple[frozenset[str], int]


def placement_bound_scores(
    future: Sequence[GameOpportunity],
    inputs: tuple[ScenarioInput, ...],
    slots: tuple[StarterSlot, ...],
    keys: Sequence[BoundKey],
    scenarios: Sequence[Scenario],
) -> dict[BoundKey, array[float]]:
    """Score every (locked players, open slots) key in every draw.

    Locking every player who tips off first moves the next batch later, so each key foresees
    the batch that its own unlocked players start.
    """
    first_tipoffs: dict[str, datetime] = {}
    for game in future:
        known = first_tipoffs.get(game.sleeper_player_id)
        if known is None or game.scheduled_start < known:
            first_tipoffs[game.sleeper_player_id] = game.scheduled_start
    requested_by_batch: dict[datetime | None, dict[frozenset[str], frozenset[int]]] = {}
    for excluded, mask in keys:
        batch = min(
            (start for player, start in first_tipoffs.items() if player not in excluded),
            default=None,
        )
        requested = requested_by_batch.setdefault(batch, {})
        requested[excluded] = requested.get(excluded, frozenset()) | {mask}
    waiting = WaitingValueCache()
    topologies = {
        batch: PreparedContinuationTopology(
            inputs,
            slots,
            rule=ContinuationRule.LOCK_OR_WAIT
            if batch is None
            else ContinuationRule.BATCH_FORESIGHT,
            waiting_cache=waiting,
            foresight_start=batch,
        )
        for batch in requested_by_batch
    }
    scores: dict[BoundKey, array[float]] = {key: array("d") for key in keys}
    for scenario in scenarios:
        values = dict(scenario.values)
        for batch, requested in requested_by_batch.items():
            tables = topologies[batch].best_scores_by_excluded_players(values, requested)
            for excluded, masks in requested.items():
                for mask in masks:
                    scores[(excluded, mask)].append(tables[excluded][mask])
    return scores
