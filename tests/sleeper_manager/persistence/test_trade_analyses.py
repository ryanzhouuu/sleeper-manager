"""Saved analyses deduplicate repeats and never look unfinished forever."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.trades.models import LeagueValues, TradeRequest, parse_trade_request
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request as trade_request

NOW = datetime(2026, 12, 22, 18, tzinfo=UTC)
MIGRATION = Path("infra/cloudflare/migrations/0009_trade_analyses.sql")


@pytest.fixture
def store() -> D1TradeAnalyses:
    database = FakeD1()
    asyncio.run(database.exec(MIGRATION.read_text()))
    return D1TradeAnalyses(database)


def _submit(
    store: D1TradeAnalyses, minutes: float = 0, trade: TradeRequest | None = None
) -> tuple[str, bool]:
    return asyncio.run(store.submit(trade or trade_request(), NOW + timedelta(minutes=minutes)))


def _set(store: D1TradeAnalyses, analysis_id: str, **values: str) -> None:
    columns = ", ".join(f"{name} = ?" for name in values)
    store._database.connection.execute(
        f"UPDATE trade_analyses SET {columns} WHERE analysis_id = ?",
        (*values.values(), analysis_id),
    )


def test_new_request_is_queued_with_its_full_request(store: D1TradeAnalyses) -> None:
    analysis_id, created = _submit(store, trade=trade_request(returns={"x": date(2027, 1, 9)}))

    row = store._database.connection.execute("SELECT * FROM trade_analyses").fetchone()

    assert created
    assert (row["analysis_id"], row["status"], row["league_id"]) == (analysis_id, "queued", "L")
    assert '"schema": 1' in row["request_json"]
    assert '"returns": {"x": "2027-01-09"}' in row["request_json"]


def test_identical_request_within_ten_minutes_is_reused(store: D1TradeAnalyses) -> None:
    first, _ = _submit(store)

    assert _submit(store, 9.9) == (first, False)
    assert _submit(store, 10.1)[1] is True


def test_different_request_is_not_reused(store: D1TradeAnalyses) -> None:
    _submit(store)

    assert _submit(store, 1, trade_request(start_week=12))[1] is True


def test_failed_request_can_be_retried_at_once(store: D1TradeAnalyses) -> None:
    first, _ = _submit(store)
    asyncio.run(store.fail(first, "crashed", NOW))

    second, created = _submit(store, 1)

    assert created and second != first


def test_only_a_finished_comparison_is_reused(store: D1TradeAnalyses) -> None:
    first, _ = _submit(store)
    _set(store, first, status="done", result_json='{"schema": 1}')
    assert _submit(store, 1) == (first, False)

    _set(store, first, result_json='{"schema": 1, "error": {"code": "source_unavailable"}}')
    second, created = _submit(store, 2)

    assert created and second != first


def test_recent_lists_the_newest_ten_without_ids(store: D1TradeAnalyses) -> None:
    ids = [_submit(store, week, trade_request(start_week=week))[0] for week in range(11, 23)]
    _set(store, ids[-1], status="done", result_json='{"schema": 1}')

    recent = asyncio.run(store.recent("L", NOW + timedelta(minutes=23)))

    assert [row["id"] for row in recent] == ids[:1:-1]
    assert (recent[0]["state"], recent[0]["result"]) == ("done", {"schema": 1})
    assert recent[0]["request"] == {
        "their_roster_id": 3,
        "give": ["a"],
        "get": ["x"],
        "my_drops": [],
        "their_drops": [],
        "returns": {},
        "start_week": 22,
    }
    assert asyncio.run(store.recent("other", NOW)) == []


@pytest.mark.parametrize("status", ("queued", "running"))
def test_unfinished_row_reads_as_failed_after_ten_minutes(
    store: D1TradeAnalyses, status: str
) -> None:
    analysis_id, _ = _submit(store)
    _set(store, analysis_id, status=status, started_at=NOW.isoformat())

    early = asyncio.run(store.recent("L", NOW + timedelta(minutes=9)))
    late = asyncio.run(store.recent("L", NOW + timedelta(minutes=11)))

    assert (early[0]["state"], early[0]["error"]) == (status, None)
    assert (late[0]["state"], late[0]["error"]) == ("failed", "timed_out")


@pytest.mark.parametrize("status", ("queued", "running", "failed", "done"))
def test_saved_report_survives_pending_failed_and_refused_refreshes(
    store: D1TradeAnalyses, status: str
) -> None:
    request = LeagueValues("L", "U")
    first, _ = asyncio.run(store.submit(request, NOW))
    finished = (NOW + timedelta(seconds=42)).isoformat()
    _set(store, first, status="done", result_json='{"trades":[]}', finished_at=finished)
    later = NOW + timedelta(minutes=12)
    second, _ = asyncio.run(store.submit(request, later))
    _set(store, second, status=status)
    if status == "done":
        _set(store, second, result_json='{"error":{"text":"unavailable"}}')

    assert asyncio.run(store.league_report(request, later))["state"] == status
    saved = asyncio.run(store.league_report(request, later, saved_only=True))
    assert saved["result"] == {"trades": []}
    assert saved["saved_at"] == finished
    assert saved["fresh_until"] == (NOW + timedelta(minutes=10)).isoformat()
    for other in (LeagueValues("L", "other"), LeagueValues("other", "U")):
        assert asyncio.run(store.league_report(other, later, saved_only=True))["state"] == "empty"

    _set(store, second, status="done", result_json='{"trades":[1]}')
    assert asyncio.run(store.league_report(request, later, saved_only=True))["result"] == {
        "trades": [1]
    }


def _search(store: D1TradeAnalyses, minutes: float = 0, **changes: object) -> tuple[str, bool]:
    search = parse_trade_request({**FINDER, **changes})
    return asyncio.run(store.submit(search, NOW + timedelta(minutes=minutes)))


def _finder(
    store: D1TradeAnalyses, analysis_id: str, minutes: float = 0, league: str = "L"
) -> dict[str, object] | None:
    return asyncio.run(store.finder(league, analysis_id, NOW + timedelta(minutes=minutes)))


def test_search_is_read_by_id_and_never_listed_with_offers(store: D1TradeAnalyses) -> None:
    job_id, created = _search(store)

    assert created
    assert asyncio.run(store.recent("L", NOW)) == []
    assert _finder(store, job_id) == {
        "id": job_id,
        "state": "queued",
        "created_at": NOW.isoformat(),
        "result": None,
        "error": None,
    }


def test_search_is_scoped_to_its_league_and_mode(store: D1TradeAnalyses) -> None:
    job_id, _ = _search(store)
    offer_id, _ = _submit(store)
    prices_id, _ = asyncio.run(store.submit(LeagueValues("L", "U"), NOW))

    assert _finder(store, job_id, league="different") is None
    assert _finder(store, "0" * 32) is None
    assert _finder(store, offer_id) is None
    assert _finder(store, prices_id) is None


def test_equal_searches_share_one_job(store: D1TradeAnalyses) -> None:
    job_id, _ = _search(store, give=["a", "c"], protected=["b", "d"])

    assert _search(store, 1, give=["c", "a"], protected=["d", "b"]) == (job_id, False)
    assert _search(store, 1, give=["a"])[1] is True


def test_complete_search_is_reused_for_ten_minutes(store: D1TradeAnalyses) -> None:
    job_id, _ = _search(store)
    _set(store, job_id, status="done", result_json='{"schema": 1, "incomplete": false}')

    assert _search(store, 9.9) == (job_id, False)
    assert _search(store, 10.1)[1] is True
    assert _finder(store, job_id, 60)["state"] == "done"  # type: ignore[index]


@pytest.mark.parametrize(
    "values",
    [
        {"status": "failed", "error": "crashed"},
        {"status": "done", "result_json": '{"schema": 1, "error": {"code": "roster_changed"}}'},
        {"status": "done", "result_json": '{"schema": 1, "incomplete": true, "offers": []}'},
    ],
)
def test_unsatisfying_search_can_be_repeated_at_once(
    store: D1TradeAnalyses, values: dict[str, str]
) -> None:
    job_id, _ = _search(store)
    _set(store, job_id, **values)

    second, created = _search(store, 1)

    assert created and second != job_id


def test_abandoned_search_reads_as_failed_and_can_be_repeated(store: D1TradeAnalyses) -> None:
    job_id, _ = _search(store)
    started = (NOW + timedelta(minutes=8)).isoformat()

    assert _finder(store, job_id, 10.1)["error"] == "timed_out"  # type: ignore[index]
    _set(store, job_id, status="running", started_at=started)
    assert _finder(store, job_id, 12)["state"] == "running"  # type: ignore[index]
    assert _search(store, 12) == (job_id, False)
    assert _search(store, 18.1)[1] is True
