"""Team owners and names come from Sleeper's rosters and users."""

import pytest

from sleeper_manager.trades.league import (
    TeamOwner,
    reserve_allowed,
    roster_limits,
    team_names,
    team_owners,
)

ROSTERS = [
    {"roster_id": 6, "owner_id": "U", "players": []},
    {"roster_id": 3, "owner_id": "V", "co_owners": ["W"], "players": None},
    {"roster_id": 7, "owner_id": None, "players": []},
    {"roster_id": 8, "owner_id": "gone", "players": []},
]
USERS = [
    {"user_id": "U", "display_name": "me", "metadata": {"team_name": "My Team"}},
    {"user_id": "V", "display_name": "them", "metadata": None},
]


def test_owners_leave_out_teams_without_one() -> None:
    assert team_owners(ROSTERS, USERS) == {
        6: TeamOwner("U", "My Team", "me"),
        3: TeamOwner("V", "them", "them"),
        8: TeamOwner("gone", "Team 8", "Team 8"),
    }


def test_team_names_reach_co_owners() -> None:
    assert team_names(ROSTERS, USERS) == {
        "U": "My Team",
        "V": "them",
        "W": "them",
        "gone": "Team 8",
    }


@pytest.mark.parametrize(
    ("status", "allowed"), (("Out", True), ("DNR", False), ("Healthy", False), (None, False))
)
def test_reserve_follows_the_leagues_settings(status: str | None, allowed: bool) -> None:
    league = {"settings": {"reserve_allow_out": 1, "reserve_allow_dnr": 0}}

    assert reserve_allowed("a", {"a": {"injury_status": status}}, league) is allowed
    assert not reserve_allowed("unknown", {}, league)


def test_reserve_spots_do_not_count_as_active() -> None:
    positions = ["PG", "UTIL", "BN", "IR"]

    assert roster_limits({"roster_positions": positions, "settings": {"reserve_slots": 2}}) == (
        3,
        2,
    )
    assert roster_limits({"roster_positions": positions, "settings": {"reserve_slots": None}}) == (
        3,
        0,
    )
