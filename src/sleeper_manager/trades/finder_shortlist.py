"""Estimate every eligible swap and keep the few worth simulating."""

from bisect import insort
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator
from dataclasses import dataclass

from sleeper_manager.trades.finder_candidates import Candidate, candidates
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_lineups import LineupEstimator
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.futures import Future, draw_futures
from sleeper_manager.trades.models import TradeRequest, TradeSide
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.rosters import RosterChange, apply_exchange
from sleeper_manager.trades.team_totals import roster_players

PROJECTION_SLACK = 6.0
SAMPLED_SLACK = 2.5
"""Points per week by which a simulated change may differ from each kind of estimate."""
POOL_SIZE = 600
POOL_VARIANTS = 40
GROUP_VARIANTS = 8
PROJECTED_WEEKS = 5
SAMPLED_SEASONS = 50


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
    settings: OutlookSettings,
    deadline: float,
    clock: Callable[[], float],
) -> Shortlist:
    """Rank every swap by projections, then the best of them by shared sampled seasons.

    Projections alone ignore missed weeks and bench depth, which move many offers across
    the break-even line.
    """
    screened = eligible = 0
    out_of_time = False
    projected = _Scorer(
        request,
        inputs,
        LineupEstimator(inputs, most_weeks=PROJECTED_WEEKS),
        weight,
        settings.team_scale,
    )
    pool = _Groups(request, inputs, POOL_VARIANTS)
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
            pool.add(projected.estimate(swap, PROJECTION_SLACK))

    sampled = _Scorer(
        request,
        inputs,
        LineupEstimator(inputs, _sampled_seasons(inputs, settings)),
        weight,
        settings.team_scale,
    )
    refined = _Groups(request, inputs, GROUP_VARIANTS)
    for item in _interleave(pool.kept(), POOL_SIZE):
        refined.add(sampled.estimate(item.candidate, SAMPLED_SLACK))
    chosen = _interleave(refined.kept(), limit)
    return Shortlist(
        offers=tuple(item.candidate.offer(request, inputs) for item in chosen),
        candidates=tuple(item.candidate for item in chosen),
        estimates=tuple((item.mine, item.theirs) for item in chosen),
        screened=screened,
        eligible=eligible,
        opponents=len({item.candidate.opponent for item in chosen}),
        out_of_time=out_of_time,
    )


class _Scorer:
    """Estimate both teams' weekly changes from one way of scoring a roster."""

    def __init__(
        self,
        request: FinderRequest,
        inputs: FinderInputs,
        lineups: LineupEstimator,
        weight: float,
        team_scale: float,
    ) -> None:
        self._inputs = inputs
        self._protected = frozenset(request.protected)
        self._lineups = lineups
        self._weight = weight
        self._team_scale = team_scale
        self._before = {
            team.roster_id: lineups.weekly_average(roster_players(team))
            for team in (inputs.mine, *inputs.opponents.values())
        }

    def estimate(self, swap: Candidate, slack: float) -> _Estimate | None:
        """None when settlement loses a kept player or neither fit is within ``slack``."""
        changes = _settle(swap, self._inputs)
        if not keeps_players(swap.give, swap.get, self._protected, *changes):
            return None
        mine, theirs = (self._gain(change) for change in changes)
        if min(mine, theirs) < -1.0 - slack or max(mine, theirs) <= 1.0 - slack:
            return None
        return _Estimate(swap, mine, theirs, min(mine, theirs) - self._weight * swap.band)

    def _gain(self, change: RosterChange) -> float:
        after = self._lineups.weekly_average(roster_players(change.roster))
        return self._team_scale * (after - self._before[change.roster.roster_id])


class _Groups:
    """The best few variants of each deal, so memory does not grow with the search."""

    def __init__(self, request: FinderRequest, inputs: FinderInputs, variants: int) -> None:
        self._request = request
        self._values = inputs.values
        self._variants = variants
        self._groups: dict[str, list[_Estimate]] = defaultdict(list)

    def add(self, found: _Estimate | None) -> None:
        if found is None:
            return
        group = self._groups[found.candidate.group(self._request, self._values)]
        if len(group) == self._variants and found.order >= group[-1].order:
            return
        insort(group, found, key=lambda item: item.order)
        del group[self._variants :]

    def kept(self) -> Iterator[_Estimate]:
        return (item for group in self._groups.values() for item in group)


def _sampled_seasons(inputs: FinderInputs, settings: OutlookSettings) -> tuple[Future, ...]:
    """One fixed sample for every offer, so estimates differ only by the players moved."""
    blend = inputs.league.outlooks[LevelSource.BLEND]
    teams = (inputs.mine, *inputs.opponents.values())
    players = {p for team in teams for p in roster_players(team)}.union(inputs.league.free_agents)
    return draw_futures(
        {player: blend[player].level for player in sorted(players) if player in blend},
        inputs.league.weeks,
        count=SAMPLED_SEASONS,
        seed=0,
        settings=settings,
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


__all__ = ("Shortlist", "keeps_players", "shortlist")
