"""Each person sees what they ran; the commissioner sees everyone's, named and timed."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from sleeper_manager.persistence.members import D1Members, GoogleProfile
from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.persistence.trade_runs import D1TradeRuns
from sleeper_manager.trades.models import LeagueValues, parse_trade_request
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request as trade_request

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)


class Store:
    """One database with two members, and short synchronous calls."""

    def __init__(self) -> None:
        self.database: FakeD1 = member_database()
        self.analyses = D1TradeAnalyses(self.database)
        self.runs = D1TradeRuns(self.database)
        self.members = D1Members(self.database)
        self.sam, self.ana = self.join("sam", "V", "them"), self.join("ana", "W", "others")

    def join(self, name: str, user: str, team: str) -> str:
        member = asyncio.run(
            self.members.sign_in(
                GoogleProfile(name, f"{name}@example.com", name.title()),
                commissioner_email="",
                owner_user_id="U",
                now=NOW,
            )
        )
        assert asyncio.run(self.members.claim(member.member_id, user, team, NOW))
        assert asyncio.run(self.members.approve(member.member_id, NOW.isoformat(), NOW))
        return member.member_id

    def offer(self, who: str | None, minutes: float = 0, **changes: object) -> str:
        trade = trade_request(**changes)  # type: ignore[arg-type]
        return self._save(trade, who, minutes, "offer")

    def search(self, who: str, minutes: float = 0) -> str:
        return self._save(parse_trade_request(FINDER), who, minutes, "search")

    def _save(self, trade: object, who: str | None, minutes: float, tool: str) -> str:
        now = NOW + timedelta(minutes=minutes)
        analysis_id, started = asyncio.run(self.analyses.submit(trade, now))  # type: ignore[arg-type]
        if who is not None:
            asyncio.run(
                self.runs.record(who, analysis_id, tool=tool, roster_id=3, started=started, now=now)
            )
        return analysis_id

    def recent(
        self, viewer: str, member: str | None, minutes: float = 30, league: str = "L"
    ) -> list[dict[str, object]]:
        now = NOW + timedelta(minutes=minutes)
        return asyncio.run(self.runs.recent_offers(league, now, viewer_id=viewer, member_id=member))

    def set(self, analysis_id: str, **values: str) -> None:
        columns = ", ".join(f"{name} = ?" for name in values)
        self.database.connection.execute(
            f"UPDATE trade_analyses SET {columns} WHERE analysis_id = ?",
            (*values.values(), analysis_id),
        )


@pytest.fixture
def store() -> Store:
    return Store()


def _at(minutes: float) -> str:
    return (NOW + timedelta(minutes=minutes)).isoformat()


def test_repeating_a_request_is_one_run(store: Store) -> None:
    first = store.offer(store.sam)

    assert store.offer(store.sam, 5) == first

    (row,) = store.database.connection.execute("SELECT * FROM trade_runs").fetchall()
    assert (row["started"], row["ran_at"], row["roster_id"], row["tool"]) == (1, _at(0), 3, "offer")


def test_only_the_first_person_started_a_shared_analysis(store: Store) -> None:
    store.offer(store.sam)
    store.offer(store.ana, 5)

    rows = store.database.connection.execute("SELECT * FROM trade_runs ORDER BY ran_at").fetchall()
    assert [(row["member_id"], row["started"]) for row in rows] == [(store.sam, 1), (store.ana, 0)]


def test_ran_knows_who_ran_what(store: Store) -> None:
    job = store.search(store.sam)

    assert asyncio.run(store.runs.ran(store.sam, job))
    assert not asyncio.run(store.runs.ran(store.ana, job))


def test_own_list_is_the_newest_ten_and_names_only_them(store: Store) -> None:
    ids = [store.offer(store.sam, week, start_week=week) for week in range(11, 23)]
    store.offer(store.ana, 23, start_week=22)
    store.set(ids[-1], status="done", result_json='{"schema": 1}')

    recent = store.recent(store.sam, store.sam)

    assert [offer["id"] for offer in recent] == ids[:1:-1]
    assert recent[0] == {
        "id": ids[-1],
        "state": "done",
        "created_at": _at(22),
        "request": {
            "their_roster_id": 3,
            "give": ["a"],
            "get": ["x"],
            "my_drops": [],
            "their_drops": [],
            "returns": {},
            "start_week": 22,
        },
        "result": {"schema": 1},
        "error": None,
        "by": [{"name": "them", "you": True, "ran_at": _at(22)}],
    }
    assert [offer["id"] for offer in store.recent(store.ana, store.ana)] == [ids[-1]]
    assert store.recent(store.sam, store.sam, league="other") == []


def test_everyone_list_shows_a_shared_offer_once_with_both_names(store: Store) -> None:
    shared = store.offer(store.sam)
    other = store.offer(store.sam, 2, start_week=12)
    store.offer(store.ana, 5)

    recent = store.recent("commissioner", None)

    assert [offer["id"] for offer in recent] == [shared, other]
    assert recent[0]["by"] == [
        {"name": "them", "you": False, "ran_at": _at(0)},
        {"name": "others", "you": False, "ran_at": _at(5)},
    ]


def test_one_persons_list_still_names_everyone_who_ran_it(store: Store) -> None:
    shared = store.offer(store.sam)
    store.offer(store.ana, 5)
    store.offer(store.ana, 6, start_week=12)

    (offer,) = store.recent("commissioner", store.sam)

    assert offer["id"] == shared
    assert [person["name"] for person in offer["by"]] == ["them", "others"]  # type: ignore[attr-defined]


def test_offers_without_an_owner_are_only_in_the_everyone_list(store: Store) -> None:
    older = store.offer(None, 3)
    newer = store.offer(store.sam, 5, start_week=12)

    recent = store.recent("commissioner", None)

    assert [offer["id"] for offer in recent] == [newer, older]
    assert recent[1]["by"] == []
    assert [offer["id"] for offer in store.recent(store.sam, store.sam)] == [newer]


def test_lists_hold_offers_only(store: Store) -> None:
    store.search(store.sam)
    asyncio.run(store.analyses.submit(LeagueValues("L", "U"), NOW))

    assert store.recent("commissioner", None) == store.recent(store.sam, store.sam) == []


@pytest.mark.parametrize("status", ("queued", "running"))
def test_unfinished_offer_reads_as_failed_after_ten_minutes(store: Store, status: str) -> None:
    store.set(store.offer(store.sam), status=status, started_at=NOW.isoformat())

    (early,) = store.recent(store.sam, store.sam, 9)
    (late,) = store.recent(store.sam, store.sam, 11)

    assert (early["state"], early["error"]) == (status, None)
    assert (late["state"], late["error"]) == ("failed", "timed_out")


def test_people_include_those_who_left(store: Store) -> None:
    store.offer(store.sam)
    store.search(store.ana)
    assert asyncio.run(store.runs.people()) == [{"id": store.sam, "name": "them"}]

    asyncio.run(store.members.remove(store.sam))

    assert asyncio.run(store.runs.people()) == [{"id": store.sam, "name": "them"}]
    assert "example.com" not in json.dumps(store.recent("commissioner", None))
