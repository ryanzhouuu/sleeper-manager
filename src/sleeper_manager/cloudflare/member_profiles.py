"""What Sleeper shows about a joined member's account and team."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from sleeper_manager.cloudflare.home_document import avatar_image_url
from sleeper_manager.cloudflare.home_roster import roster_standings
from sleeper_manager.trades.league import owned_roster_id

_TEAM_PICTURES = "https://sleepercdn.com/"
_STREAK = re.compile(r"([1-9]\d*)([WLT])")
_RESULTS = {"W": "won", "L": "lost", "T": "tied"}


def sleeper_profile(
    user_id: str | None, rosters: Sequence[Mapping[str, Any]], users: Sequence[Mapping[str, Any]]
) -> dict[str, object] | None:
    """Their Sleeper name, team picture and season so far; None once they leave the league."""
    user = next((user for user in users if user["user_id"] == user_id), None)
    if user is None or user_id is None:
        return None
    roster_id = owned_roster_id(rosters, user_id)
    roster = next((raw for raw in rosters if raw["roster_id"] == roster_id), {})
    standing = roster_standings([roster]).get(roster_id) if roster_id is not None else None
    record = standing and standing.record
    owner = next((user for user in users if user["user_id"] == roster.get("owner_id")), {})
    return {
        "username": user.get("display_name"),
        "image_url": _team_picture(owner) or avatar_image_url(user.get("avatar")),
        "record": record and {"wins": record.wins, "losses": record.losses, "ties": record.ties},
        "points_for": standing and standing.points_for,
        "streak": _streak((roster.get("metadata") or {}).get("streak")),
    }


def _team_picture(owner: Mapping[str, Any]) -> str | None:
    """Few teams set one. The web app can only show pictures that Sleeper hosts."""
    url = (owner.get("metadata") or {}).get("avatar")
    return url if isinstance(url, str) and url.startswith(_TEAM_PICTURES) else None


def _streak(value: object) -> dict[str, object] | None:
    """Sleeper writes three straight wins as "3W"."""
    found = _STREAK.fullmatch(value) if isinstance(value, str) else None
    return found and {"result": _RESULTS[found[2]], "games": int(found[1])}


__all__ = ("sleeper_profile",)
