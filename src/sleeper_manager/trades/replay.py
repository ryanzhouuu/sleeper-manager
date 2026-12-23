"""Reconstruct membership before a completed deal without changing today's forecasts."""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from sleeper_manager.trades.history import Transaction
from sleeper_manager.trades.models import TradeRefusal, TradeRequest


def before_trade(
    request: TradeRequest,
    rosters: Sequence[Mapping[str, Any]],
    history: Sequence[Transaction],
    *,
    active_limit: int,
    reserve_limit: int,
    eligible: Callable[[str], bool],
) -> tuple[Transaction, list[dict[str, Any]]]:
    """Undo later transactions and the deal itself, checking ownership at each step."""
    replay = request.replay
    assert replay is not None
    trade = next((item for item in history if item.id == replay.id and item.trade), None)
    if (
        trade is None
        or trade.week != replay.week
        or replay.roster_id not in trade.rosters
        or request.their_roster_id not in trade.rosters
        or request.their_roster_id == replay.roster_id
        or trade.package(replay.roster_id) != (request.give, request.get)
    ):
        raise TradeRefusal("invalid_request", "The selected package does not match a league trade.")

    teams = {row["roster_id"] for row in rosters}
    owners: dict[str, int] = {}
    for row in rosters:
        for player in row["players"] or ():
            if player in owners:
                raise _incomplete()
            owners[player] = row["roster_id"]

    for item in history:
        if not set(item.rosters) <= teams:
            raise _incomplete()
        for player, team in item.adds.items():
            if owners.pop(player, None) != team:
                raise _incomplete()
        for player, team in item.drops.items():
            if player in owners or team not in teams:
                raise _incomplete()
            owners[player] = team
        if item == trade:
            break

    rebuilt = []
    for row in rosters:
        players = sorted(p for p, team in owners.items() if team == row["roster_id"])
        needed = max(0, len(players) - active_limit)
        # Transactions omit reserve changes. Prefer eligible players, then current reserves.
        current = set(row.get("reserve") or ())
        priority = sorted(players, key=lambda p: (not eligible(p), p not in current))
        rebuilt.append(
            {**row, "players": players, "reserve": priority[: min(needed, reserve_limit)]}
        )
    return trade, rebuilt


def _incomplete() -> TradeRefusal:
    return TradeRefusal(
        "source_unavailable",
        "Sleeper’s transactions and rosters disagree. Could not verify the pre-trade teams.",
    )
