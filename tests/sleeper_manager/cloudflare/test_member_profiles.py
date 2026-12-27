"""Joined members carry their Sleeper identity and season so far."""

from typing import Any

import pytest

from sleeper_manager.cloudflare.member_profiles import sleeper_profile

USERS = [
    {"user_id": "U", "display_name": "me", "avatar": "abc"},
    {"user_id": "V", "display_name": "them", "avatar": None},
]


def _roster(**fields: Any) -> dict[str, Any]:
    return {"roster_id": 6, "owner_id": "U", **fields}


def test_co_owners_share_a_season_but_keep_their_own_identity() -> None:
    settings = {"wins": 4, "losses": 5, "ties": 1, "fpts": 3028, "fpts_decimal": 5}
    rosters = [_roster(co_owners=["V"], settings=settings, metadata={"streak": "3L"})]

    owner, partner = (sleeper_profile(user, rosters, USERS) for user in ("U", "V"))

    assert owner == {
        "username": "me",
        "image_url": "https://sleepercdn.com/avatars/thumbs/abc",
        "record": {"wins": 4, "losses": 5, "ties": 1},
        "points_for": 3028.05,
        "streak": {"result": "lost", "games": 3},
    }
    assert partner == {**owner, "username": "them", "image_url": None}


@pytest.mark.parametrize(
    ("picture", "owner", "partner"),
    [
        ("https://sleepercdn.com/uploads/team.jpg",) * 3,
        ("https://elsewhere.test/team.jpg", "https://sleepercdn.com/avatars/thumbs/abc", None),
        (None, "https://sleepercdn.com/avatars/thumbs/abc", None),
    ],
)
def test_team_picture_comes_before_the_persons_own(
    picture: str | None, owner: str | None, partner: str | None
) -> None:
    users = [{**USERS[0], "metadata": {"avatar": picture}}, USERS[1]]
    rosters = [_roster(co_owners=["V"])]

    profiles = [sleeper_profile(user, rosters, users) for user in ("U", "V")]

    assert [profile and profile["image_url"] for profile in profiles] == [owner, partner]


@pytest.mark.parametrize("metadata", [None, {}, {"streak": ""}, {"streak": "0W"}, {"streak": 2}])
def test_a_season_that_has_not_started_has_no_streak(metadata: dict[str, Any] | None) -> None:
    profile = sleeper_profile("U", [_roster(metadata=metadata)], USERS)

    assert profile is not None
    assert (profile["record"], profile["points_for"], profile["streak"]) == (None, None, None)


def test_someone_without_a_team_keeps_only_their_identity() -> None:
    profile = sleeper_profile("V", [_roster(metadata={"streak": "3L"})], USERS)

    assert profile is not None
    assert (profile["username"], profile["record"], profile["streak"]) == ("them", None, None)


@pytest.mark.parametrize("user_id", [None, "gone"])
def test_someone_who_left_the_league_has_no_profile(user_id: str | None) -> None:
    assert sleeper_profile(user_id, [_roster()], USERS) is None
