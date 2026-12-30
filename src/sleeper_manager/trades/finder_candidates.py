"""Generate each package pair whose displayed values are close enough to trade."""

import json
from bisect import bisect_left, bisect_right
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import MAX_FINDER_PLAYERS, FinderRequest
from sleeper_manager.trades.finder_rules import package_total, parity
from sleeper_manager.trades.models import TeamRoster, TradeRequest
from sleeper_manager.trades.team_totals import roster_players

type Package = tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Candidate:
    """One two-team swap; totals are in tenths and ``band`` is its parity penalty."""

    opponent: int
    give: Package
    get: Package
    give_total: int
    get_total: int
    band: float

    def group(self, request: FinderRequest, values: Mapping[str, float | None]) -> str:
        """Name the best player on each side the search was free to fill."""
        give = _lead(self.give, request.give, values) if request.get else None
        get = _lead(self.get, request.get, values) if request.give else None
        return json.dumps([self.opponent, give, get])

    def offer(self, request: FinderRequest, inputs: FinderInputs) -> TradeRequest:
        """The request the builder would send, since the simulation seed covers every field."""
        mine = inputs.mine.roster_id
        return TradeRequest(
            league_id=request.league_id,
            user_id=request.user_id,
            their_roster_id=self.opponent,
            give=self.give,
            get=self.get,
            my_drops=(),
            their_drops=(),
            returns={},
            start_week=request.start_week,
            my_roster_id=None if mine == inputs.owner else mine,
            pending=request.pending,
        )


class Batch(NamedTuple):
    """All packages from one opponent against one package sent."""

    screened: int
    eligible: tuple[Candidate, ...]


def packages(roster: set[str], required: set[str], expand: bool) -> Iterator[Package]:
    """Sorted packages, smallest first, that contain every required player."""
    if not required <= roster or len(required) > MAX_FINDER_PLAYERS:
        return
    end = MAX_FINDER_PLAYERS if expand or not required else len(required)
    for size in range(max(1, len(required)), end + 1):
        for extra in combinations(sorted(roster - required), size - len(required)):
            yield tuple(sorted(required.union(extra)))


def candidates(request: FinderRequest, inputs: FinderInputs) -> Iterator[Batch]:
    """Visit opponents in turn for each package sent, so stopping early skips no team."""
    mine = _priced(inputs.mine, inputs.values) - set(request.protected)

    def available(team: TeamRoster) -> set[str]:
        players = _priced(team, inputs.values) - set(request.off_limits)
        if request.on_block is None:
            return players
        return players & {*request.on_block, *request.get}

    theirs = {
        opponent: sorted(
            (package_total(pack, inputs.values) or 0, pack)
            for pack in packages(available(team), set(request.get), request.expand_get)
        )
        for opponent, team in inputs.opponents.items()
    }
    for give in packages(mine, set(request.give), request.expand_give):
        total = package_total(give, inputs.values) or 0
        for opponent, choices in theirs.items():
            yield Batch(len(choices), tuple(_matches(opponent, give, total, choices)))


def _matches(
    opponent: int, give: Package, total: int, choices: Sequence[tuple[int, Package]]
) -> Iterator[Candidate]:
    """Only totals from 75% to 133 1/3% of a positive total can pass the parity rule."""
    if total <= 0:
        return
    first = bisect_left(choices, (3 * total + 3) // 4, key=lambda choice: choice[0])
    last = bisect_right(choices, 4 * total // 3, key=lambda choice: choice[0])
    for value, get in choices[first:last]:
        close, band = parity(total, value)
        if close:
            yield Candidate(opponent, give, get, total, value, band)


def _priced(team: TeamRoster, values: Mapping[str, float | None]) -> set[str]:
    return {player for player in roster_players(team) if values.get(player) is not None}


def _lead(
    package: Package, required: Sequence[str], values: Mapping[str, float | None]
) -> str | None:
    added = (player for player in package if player not in required)
    return min(added, key=lambda player: (-(values.get(player) or 0.0), player), default=None)


__all__ = ("Batch", "Candidate", "candidates", "packages")
