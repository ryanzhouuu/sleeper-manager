"""A finder request against the two-team league in ``fake_sources``."""

from typing import Any

FINDER: dict[str, Any] = {
    "schema": 1,
    "mode": "finder",
    "league_id": "L",
    "user_id": "U",
    "my_roster_id": 6,
    "their_roster_id": None,
    "start_week": 11,
    "give": ["a"],
    "get": [],
    "expand_give": False,
    "expand_get": True,
    "protected": ["b"],
}
