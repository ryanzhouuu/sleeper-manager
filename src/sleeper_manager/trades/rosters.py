"""Apply a trade to all participating rosters, with the drops and pickups it forces."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace

from sleeper_manager.trades.models import TeamRoster, TradeSide


class TradeRosterError(ValueError):
    """A named player is not where the trade says he is."""

    def __init__(self, player_ids: Sequence[str]) -> None:
        super().__init__("Traded or dropped players are not on the expected roster")
        self.player_ids = tuple(player_ids)


@dataclass(frozen=True, slots=True)
class RosterChange:
    """A team after the trade; ``dropped`` and ``added`` exclude the traded players.

    ``reserve_moves`` of the ``reserve_options`` must still move to reserve. They stay in
    ``roster.active``, which may exceed the limit by that many, because the manager chooses.
    """

    roster: TeamRoster
    dropped: tuple[str, ...]
    added: tuple[str, ...]
    reserve_moves: int = 0
    reserve_options: tuple[str, ...] = ()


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
) -> tuple[RosterChange, RosterChange]:
    """Swap players and settle both rosters.

    The other team picks up first, so a contested free agent never flatters the trade.
    """
    changes = apply_exchange(
        {t.roster_id: t for t in (mine, theirs)},
        (
            TradeSide(mine.roster_id, tuple(give), tuple(get), tuple(my_drops)),
            TradeSide(theirs.roster_id, tuple(get), tuple(give), tuple(their_drops)),
        ),
        priority=(theirs.roster_id, mine.roster_id),
        value=value,
        free_agents=free_agents,
        active_limit=active_limit,
        reserve_limit=reserve_limit,
        reserve_ok=reserve_ok,
    )
    return changes[mine.roster_id], changes[theirs.roster_id]


def apply_exchange(
    teams: Mapping[int, TeamRoster],
    sides: Sequence[TradeSide],
    *,
    priority: Sequence[int],
    value: Mapping[str, float],
    free_agents: Sequence[str],
    active_limit: int,
    reserve_limit: int,
    reserve_ok: Callable[[str], bool],
) -> dict[int, RosterChange]:
    """Settle every roster before assigning any player from the shared pool."""
    missing = [p for side in sides for p in _absent(side.give, teams[side.roster_id])]
    if missing:
        raise TradeRosterError(missing)
    reserved = {p for team in teams.values() for p in team.reserve}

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
        excess = len(active) - active_limit
        options = [player for player in active if reserve_ok(player)] if excess > 0 else []
        moves = min(max(excess, 0), max(reserve_limit - len(reserve), 0), len(options))
        while len(active) > active_limit + moves:
            spare = active
            if len(options) == moves:
                spare = [player for player in active if player not in options]
            settled = [player for player in spare if player not in arriving]
            worst = min(settled or spare, key=lambda player: value.get(player, 0.0))
            active.remove(worst)
            dropped.append(worst)
            options = [player for player in options if player != worst]
        return RosterChange(
            TeamRoster(team.roster_id, team.name, tuple(active), tuple(reserve)),
            tuple(dropped),
            (),
            moves,
            tuple(options) if moves else (),
        )

    changes = {s.roster_id: settle(teams[s.roster_id], s.give, s.get, s.drops) for s in sides}
    gaps = {
        i: min(len(teams[i].active), active_limit) - len(change.roster.active)
        for i, change in changes.items()
    }
    pool = iter(sorted(free_agents, key=lambda player: -value.get(player, 0.0)))
    claims = [(turn, i) for i in priority for turn in range(gaps[i])]
    if len(sides) > 2:
        claims.sort(key=lambda claim: claim[0])
    for (_, i), pickup in zip(claims, pool, strict=False):
        change = changes[i]
        roster = replace(change.roster, active=(*change.roster.active, pickup))
        changes[i] = replace(change, roster=roster, added=(*change.added, pickup))
    return changes


def _absent(players: Sequence[str], team: TeamRoster) -> list[str]:
    return [player for player in players if player not in (*team.active, *team.reserve)]


__all__ = ("RosterChange", "TradeRosterError", "apply_exchange", "apply_trade")
