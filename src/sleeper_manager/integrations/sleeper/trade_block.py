"""Parse each player's trade block listing from Sleeper's private ``league_players`` rows.

The GraphQL endpoint is undocumented, so a shape change fails loudly instead of reading as
"nobody is listed".
"""

from collections.abc import Mapping


class TradeBlockError(ValueError):
    """Raised when the rows cannot be trusted to say who is listed."""


def parse_trade_block(payload: object) -> dict[str, int]:
    """Player id to the roster that listed him, including listings that are out of date."""
    if not isinstance(payload, list):
        raise TradeBlockError("Sleeper league players must be a list")
    rows = (_listing(row) for row in payload)
    return {player: roster_id for player, roster_id in rows if roster_id is not None}


def _listing(row: object) -> tuple[str, int | None]:
    if not isinstance(row, Mapping):
        raise TradeBlockError("Sleeper league player must be an object")
    player, settings = row.get("player_id"), row.get("settings")
    if not isinstance(player, str) or not player:
        raise TradeBlockError("Sleeper league player has no player_id")
    if settings is None:
        return player, None
    if not isinstance(settings, Mapping):
        raise TradeBlockError("Sleeper league player settings must be an object")
    roster_id = settings.get("otb")
    if roster_id is not None and type(roster_id) is not int:
        raise TradeBlockError("Sleeper trade block listing must name a roster")
    return player, roster_id


__all__ = ("TradeBlockError", "parse_trade_block")
