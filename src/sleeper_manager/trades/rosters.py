"""Apply a trade to participating rosters, with the drops and pickups it forces."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from sleeper_manager.trades.models import TeamRoster


class TradeRosterError(ValueError):
    """A named player is not where the trade says he is."""

    def __init__(self, player_ids: Sequence[str]) -> None:
        super().__init__("Traded or dropped players are not on the expected roster")
        self.player_ids = tuple(player_ids)


@dataclass(frozen=True, slots=True)
class RosterChange:
    """A team after the trade; ``dropped`` and ``added`` exclude the traded players."""

    roster: TeamRoster
    dropped: tuple[str, ...]
    added: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Package:
    """A participant’s actual moves, including releases recorded with the deal."""

    team: TeamRoster
    give: Sequence[str]
    get: Sequence[str]
    drops: Sequence[str] = ()


def apply_trade(
    mine: TeamRoster,
    theirs: TeamRoster,
    *,
    give: Sequence[str],
    get: Sequence[str],
    value: Mapping[str, float],
    free_agents: Sequence[str],
    active_limit: int,
    reserve_limit: int,
    reserve_ok: Callable[[str], bool],
    my_drops: Sequence[str] = (),
    their_drops: Sequence[str] = (),
    packages: Sequence[Package] = (),
) -> tuple[RosterChange, RosterChange]:
    """Swap players and settle both rosters.

    The other team picks up first, so a contested free agent never flatters the trade.
    """
    sides = packages or (
        Package(mine, give, get, my_drops),
        Package(theirs, get, give, their_drops),
    )
    reserved = {player for side in sides for player in side.team.reserve}
    missing = [p for side in sides for p in _absent(side.give, side.team)]
    if missing:
        raise TradeRosterError(missing)

    def settle(
        team: TeamRoster, leaving: Sequence[str], arriving: Sequence[str], drops: Sequence[str]
    ) -> RosterChange:
        active = [player for player in team.active if player not in leaving]
        reserve = [player for player in team.reserve if player not in leaving]
        for player in arriving:
            fits = player in reserved and reserve_ok(player) and len(reserve) < reserve_limit
            (reserve if fits else active).append(player)
        absent = [player for player in drops if player not in (*active, *reserve)]
        if absent:
            raise TradeRosterError(absent)
        active = [player for player in active if player not in drops]
        reserve = [player for player in reserve if player not in drops]
        dropped = list(drops)
        while len(active) > active_limit:
            settled = [player for player in active if player not in arriving]
            worst = min(settled or active, key=lambda player: value.get(player, 0.0))
            active.remove(worst)
            dropped.append(worst)
        return RosterChange(
            TeamRoster(team.roster_id, team.name, tuple(active), tuple(reserve)),
            tuple(dropped),
            (),
        )

    pool = sorted(free_agents, key=lambda player: -value.get(player, 0.0))

    def fill(change: RosterChange, before: TeamRoster) -> RosterChange:
        gaps = max(min(len(before.active), active_limit) - len(change.roster.active), 0)
        added = tuple(pool[:gaps])
        del pool[:gaps]
        roster = change.roster
        return RosterChange(
            TeamRoster(roster.roster_id, roster.name, (*roster.active, *added), roster.reserve),
            change.dropped,
            added,
        )

    changes = {}
    for side in sorted(sides, key=lambda side: side.team == mine):
        change = settle(side.team, side.give, side.get, side.drops)
        changes[side.team.roster_id] = fill(change, side.team)
    return changes[mine.roster_id], changes[theirs.roster_id]


def _absent(players: Sequence[str], team: TeamRoster) -> list[str]:
    return [player for player in players if player not in (*team.active, *team.reserve)]


__all__ = ("Package", "RosterChange", "TradeRosterError", "apply_trade")
