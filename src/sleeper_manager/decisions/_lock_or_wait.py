"""Count the game a manager keeps by locking only scores that beat the value of waiting."""

from collections.abc import Mapping, Sequence

from sleeper_manager.decisions.simulation import ScenarioInput
from sleeper_manager.domain.projection import ProjectionDistribution


class WaitingValueCache:
    """Share one decision's waiting values across the many solvers its alternatives build."""

    def __init__(self) -> None:
        self._chains: dict[
            tuple[str, ...], tuple[tuple[ProjectionDistribution, ...], tuple[float, ...]]
        ] = {}

    def values_for(self, games: Sequence[ScenarioInput]) -> tuple[float, ...]:
        """Price waiting for games in tipoff order, recomputing if a projection was replaced."""
        key = tuple(game.candidate_id for game in games)
        distributions = tuple(game.projection.distribution for game in games)
        cached = self._chains.get(key)
        if cached is None or any(
            old is not new for old, new in zip(cached[0], distributions, strict=True)
        ):
            cached = (distributions, waiting_values(distributions))
            self._chains[key] = cached
        return cached[1]


def waiting_values(distributions: Sequence[ProjectionDistribution]) -> tuple[float, ...]:
    """Backward-induct the value of passing each game but the last, which must count.

    ``distributions`` are one player's remaining games in tipoff order.
    """
    value = _expected_at_least(distributions[-1], float("-inf"))
    waiting: list[float] = []
    for distribution in reversed(distributions[:-1]):
        waiting.append(value)
        value = _expected_at_least(distribution, value)
    return tuple(reversed(waiting))


def counted_game(
    candidate_ids: Sequence[str],
    waiting: Sequence[float],
    scenario_values: Mapping[str, float],
    *,
    next_game_foreseen: bool,
) -> tuple[str, float]:
    """Return the kept game, or the next game when foreseen and better than waiting."""
    if not next_game_foreseen:
        return _kept_game(candidate_ids, waiting, scenario_values)
    next_id = candidate_ids[0]
    next_score = scenario_values.get(next_id, 0.0)
    rest_id, rest_score = _kept_game(candidate_ids[1:], waiting[1:], scenario_values)
    return (next_id, next_score) if next_score >= rest_score else (rest_id, rest_score)


def _kept_game(
    candidate_ids: Sequence[str],
    waiting: Sequence[float],
    scenario_values: Mapping[str, float],
) -> tuple[str, float]:
    """Return the first game that meets its waiting value, else the last game."""
    for candidate_id, waiting_value in zip(candidate_ids, waiting, strict=False):
        score = scenario_values.get(candidate_id, 0.0)
        if score >= waiting_value:
            return candidate_id, score
    last_id = candidate_ids[-1]
    return last_id, scenario_values.get(last_id, 0.0)


def _expected_at_least(distribution: ProjectionDistribution, floor: float) -> float:
    """Match scenario sampling, which draws kept observations or else the expected value."""
    observations = distribution.weighted_observations
    if not observations:
        return max(distribution.expected_value, floor)
    total_weight = sum(weight for _, weight in observations)
    return sum(max(value, floor) * weight for value, weight in observations) / total_weight
