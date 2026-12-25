"""Estimate every eligible swap and keep the few worth simulating."""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass

from sleeper_manager.trades.finder_candidates import Candidate, candidates
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_lineups import LineupEstimator
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import TradeRequest, TradeSide
from sleeper_manager.trades.rosters import RosterChange, apply_exchange
from sleeper_manager.trades.team_totals import roster_players

ESTIMATE_SLACK = 1.0
"""Points per week by which a simulated change may differ from its estimate."""
GROUP_VARIANTS = 3


@dataclass(frozen=True, slots=True)
class Shortlist:
    """Offers in the order to verify them, with both teams' estimated weekly changes."""

    offers: tuple[TradeRequest, ...]
    candidates: tuple[Candidate, ...]
    estimates: tuple[tuple[float, float], ...]
    screened: int
    eligible: int
    opponents: int
    out_of_time: bool


@dataclass(frozen=True, slots=True)
class _Estimate:
    candidate: Candidate
    mine: float
    theirs: float
    score: float

    @property
    def order(self) -> tuple[object, ...]:
        swap = self.candidate
        size = len(swap.give) + len(swap.get)
        return -self.score, size, swap.opponent, swap.give, swap.get


def shortlist(
    request: FinderRequest,
    inputs: FinderInputs,
    *,
    limit: int,
    weight: float,
    team_scale: float,
    deadline: float,
    clock: Callable[[], float],
) -> Shortlist:
    """Give each opponent its best offer first, then fill the remaining places by score."""
    lineups = LineupEstimator(inputs)
    before = {
        team.roster_id: lineups.weekly_average(roster_players(team))
        for team in (inputs.mine, *inputs.opponents.values())
    }
    protected = frozenset(request.protected)
    kept: dict[str, list[_Estimate]] = defaultdict(list)
    screened = eligible = 0
    out_of_time = False

    def gain(change: RosterChange) -> float:
        roster = change.roster
        after = lineups.weekly_average(roster_players(roster))
        return team_scale * (after - before[roster.roster_id])

    for batch in candidates(request, inputs):
        if clock() > deadline:
            out_of_time = True
            break
        screened += batch.screened
        for swap in batch.eligible:
            if clock() > deadline:
                out_of_time = True
                break
            eligible += 1
            mine, theirs = _settle(swap, inputs)
            if not keeps_players(swap.give, swap.get, protected, mine, theirs):
                continue
            gains = gain(mine), gain(theirs)
            if min(gains) < -1.0 - ESTIMATE_SLACK or max(gains) <= 1.0 - ESTIMATE_SLACK:
                continue
            found = _Estimate(swap, *gains, min(gains) - weight * swap.band)
            variants = kept[swap.group(request, inputs.values)]
            variants.append(found)
            variants.sort(key=lambda item: item.order)
            del variants[GROUP_VARIANTS:]
        if out_of_time:
            break

    chosen = _interleave((item for group in kept.values() for item in group), limit)
    return Shortlist(
        offers=tuple(item.candidate.offer(request, inputs) for item in chosen),
        candidates=tuple(item.candidate for item in chosen),
        estimates=tuple((item.mine, item.theirs) for item in chosen),
        screened=screened,
        eligible=eligible,
        opponents=len({item.candidate.opponent for item in chosen}),
        out_of_time=out_of_time,
    )


def keeps_players(
    give: Collection[str],
    get: Collection[str],
    protected: Collection[str],
    mine: RosterChange,
    theirs: RosterChange,
) -> bool:
    """Settlement may not drop a protected player or one who just arrived."""
    return not (set(mine.dropped) & {*get, *protected} or set(theirs.dropped) & set(give))


def _settle(swap: Candidate, inputs: FinderInputs) -> tuple[RosterChange, RosterChange]:
    league, mine = inputs.league, inputs.mine
    changes = apply_exchange(
        {mine.roster_id: mine, swap.opponent: inputs.opponents[swap.opponent]},
        (
            TradeSide(mine.roster_id, swap.give, swap.get),
            TradeSide(swap.opponent, swap.get, swap.give),
        ),
        priority=(swap.opponent, mine.roster_id),
        value=inputs.scores,
        free_agents=league.free_agents,
        active_limit=league.active_limit,
        reserve_limit=league.reserve_limit,
        reserve_ok=league.reserve_eligible.__contains__,
    )
    return changes[mine.roster_id], changes[swap.opponent]


def _interleave(found: Iterable[_Estimate], limit: int) -> list[_Estimate]:
    ranked = sorted(found, key=lambda item: item.order)
    leaders: dict[int, _Estimate] = {}
    for item in ranked:
        leaders.setdefault(item.candidate.opponent, item)
    first = list(leaders.values())[:limit]
    rest = [item for item in ranked if leaders[item.candidate.opponent] is not item]
    return first + rest[: limit - len(first)]


__all__ = ("ESTIMATE_SLACK", "Shortlist", "keeps_players", "shortlist")
