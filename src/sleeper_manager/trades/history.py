"""Collect the season’s completed player trades, newest first."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.trades.league import player_name
from sleeper_manager.trades.waivers import Move, held_players


@dataclass(frozen=True, slots=True)
class Transaction:
    """Adds name the recipient, drops the sender. An unmatched drop is a release."""

    id: str
    week: int
    completed: int
    rosters: tuple[int, ...]
    adds: dict[str, int]
    drops: dict[str, int]
    other_assets: bool

    def package(self, roster: int) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Return players exchanged from this team's perspective, excluding releases."""
        give = tuple(p for p in sorted(self.adds) if self.drops.get(p) == roster)
        get = tuple(p for p in sorted(self.adds) if self.adds[p] == roster)
        return give, get

    def summary(self, catalog: Mapping[str, Mapping[str, Any]]) -> dict[str, object]:
        """Expose just the participating teams and named packages to the picker."""
        sides = []
        for roster in self.rosters:
            give, get = self.package(roster)
            sides.append({"roster_id": roster, "give": give, "get": get})
        return {
            "id": self.id,
            "week": self.week,
            "sides": sides,
            "names": {p: player_name(p, catalog) for p in self.adds},
            "other_assets": self.other_assets,
        }


def _moves(value: object) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(isinstance(p, str) and p for p in value):
        raise ValueError("Invalid player moves")
    return {p: _integer(roster, minimum=1) for p, roster in value.items()}


def _integer(value: object, *, minimum: int) -> int:
    if isinstance(value, str) and value.isdecimal():
        value = int(value)
    if type(value) is not int or value < minimum:
        raise ValueError("Invalid transaction number")
    return value


def _transaction(raw: Mapping[str, Any]) -> Transaction:
    identifier = raw["transaction_id"]
    if not isinstance(identifier, str) or not identifier or not isinstance(raw["roster_ids"], list):
        raise ValueError("Invalid transaction")
    transaction = Transaction(
        identifier,
        _integer(raw["leg"], minimum=0),
        _integer(raw["status_updated"], minimum=1),
        tuple(_integer(team, minimum=1) for team in raw["roster_ids"]),
        _moves(raw.get("adds")),
        _moves(raw.get("drops")),
        bool(raw.get("draft_picks") or raw.get("waiver_budget")),
    )
    teams = set(transaction.rosters)
    if (
        len(teams) < 2
        or len(teams) != len(transaction.rosters)
        or not set(transaction.drops.values()) <= teams
        or any(
            recipient not in teams or transaction.drops.get(player) in (None, recipient)
            for player, recipient in transaction.adds.items()
        )
    ):
        raise ValueError("Incomplete trade participants")
    return transaction


async def transactions(
    sleeper: CloudflareSleeperClient,
    league_id: str,
    *,
    first: int,
    last: int,
    now: datetime,
    days: int,
) -> tuple[Sequence[Transaction], frozenset[str]]:
    """Fetch each week once. Refuse conflicting copies of the same trade."""
    if not 0 <= first <= last <= 52:
        raise ValueError("Invalid season weeks")
    gate = asyncio.Semaphore(5)

    async def read(week: int) -> list[dict[str, Any]]:
        async with gate:
            return await sleeper.transactions(league_id, week)

    weeks = await asyncio.gather(*(read(w) for w in range(first, last + 1)))
    found: dict[str, Transaction] = {}
    moves = []
    for rows in weeks:
        for row in rows:
            if row["status"] != "complete":
                continue
            moves.append(
                Move(
                    _integer(row["status_updated"], minimum=1),
                    row["type"],
                    _moves(row.get("adds")),
                    _moves(row.get("drops")),
                )
            )
            if row["type"] != "trade":
                continue
            item = _transaction(row)
            if found.setdefault(item.id, item) != item:
                raise ValueError("Conflicting transaction history")
    deals = sorted(found.values(), key=lambda item: (item.completed, item.id), reverse=True)
    moves.sort(key=lambda m: m.timestamp)
    return deals, held_players(moves, int(now.timestamp() * 1000), days)
