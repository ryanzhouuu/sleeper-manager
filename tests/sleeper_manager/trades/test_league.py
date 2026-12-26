"""Team owners and names come from Sleeper's rosters and users."""

from sleeper_manager.trades.league import TeamOwner, team_names, team_owners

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
