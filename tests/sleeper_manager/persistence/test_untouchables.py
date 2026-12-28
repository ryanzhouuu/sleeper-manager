"""Members keep one mark per player, and only approved members' marks count."""

import asyncio
from collections.abc import Collection

import pytest

from sleeper_manager.persistence.untouchables import D1Untouchables
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.persistence.test_manager_store import NOW


@pytest.fixture
def database() -> FakeD1:
    return member_database()


@pytest.fixture
def store(database: FakeD1) -> D1Untouchables:
    return D1Untouchables(database)


@pytest.fixture
def member_id(database: FakeD1) -> str:
    return add_member(database)[0]


def _mark(
    store: D1Untouchables,
    member_id: str,
    player: str,
    untouchable: bool = True,
    *,
    roster: Collection[str] = ("x", "y"),
) -> frozenset[str]:
    return asyncio.run(store.mark(member_id, player, untouchable, roster=roster, now=NOW))


def test_nobody_is_untouchable_at_first(store: D1Untouchables, member_id: str) -> None:
    assert asyncio.run(store.by_user()) == {}


def test_marking_twice_keeps_one_mark(store: D1Untouchables, member_id: str) -> None:
    for _ in range(2):
        marks = _mark(store, member_id, "x")

    assert marks == {"x"}


def test_unmarking_removes_only_that_player(store: D1Untouchables, member_id: str) -> None:
    _mark(store, member_id, "x")
    _mark(store, member_id, "y")

    assert _mark(store, member_id, "x", False) == {"y"}
    assert _mark(store, member_id, "x", False) == {"y"}


def test_a_save_forgets_players_who_left(store: D1Untouchables, member_id: str) -> None:
    _mark(store, member_id, "x")

    assert _mark(store, member_id, "y", roster=("y",)) == {"y"}


def test_a_save_leaves_other_members_alone(
    store: D1Untouchables, database: FakeD1, member_id: str
) -> None:
    other, _ = add_member(database, team="W", name="others")
    _mark(store, member_id, "x")

    assert _mark(store, other, "z", roster=("z",)) == {"z"}
    assert asyncio.run(store.by_user()) == {"V": {"x"}, "W": {"z"}}


def test_only_approved_members_count(
    store: D1Untouchables, database: FakeD1, member_id: str
) -> None:
    removed, _ = add_member(database, team="W", status="removed", name="others")
    _mark(store, member_id, "x")
    _mark(store, removed, "x")

    assert asyncio.run(store.by_user()) == {"V": frozenset({"x"})}
