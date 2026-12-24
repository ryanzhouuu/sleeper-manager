"""Shared post-drop waiver rules for live prices and historical replay."""

from collections.abc import Sequence
from dataclasses import dataclass

_DAY = 86_400_000


@dataclass(frozen=True)
class Move:
    """A completed transaction with a Unix millisecond timestamp."""

    timestamp: int
    kind: str
    adds: dict[str, int]
    drops: dict[str, int]


def held_players(moves: Sequence[Move], stamp: int, days: int) -> frozenset[str]:
    """Process chronological moves, exempting short free-agent rentals from waivers."""
    if type(days) is not int or days < 0:
        raise ValueError("Invalid waiver duration")
    acquired: dict[str, Move] = {}
    blocked = set()
    for move in moves:
        if move.timestamp > stamp:
            break
        for p in move.drops:
            prior = acquired.pop(p, None)
            short = (
                prior is not None
                and prior.kind == "free_agent"
                and move.timestamp - prior.timestamp < _DAY
            )
            if not short and stamp - move.timestamp < days * _DAY:
                blocked.add(p)
        for p in move.adds:
            acquired[p] = move
            blocked.discard(p)
    return frozenset(blocked)
