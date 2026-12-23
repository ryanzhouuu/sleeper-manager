"""Only the signed-in owner can read rosters or start an analysis."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.cloudflare.manager_auth import csrf_proof, issue_session
from sleeper_manager.cloudflare.manager_routes import manage
from tests.sleeper_manager.cloudflare.form_request_support import request as form_request
from tests.sleeper_manager.cloudflare.test_manager_controls import SECRET, owner_request
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.persistence.test_manager_store import NOW as SESSION_TIME
from tests.sleeper_manager.trades.fake_sources import FakeSources

MIGRATION = Path("infra/cloudflare/migrations/0009_trade_analyses.sql")
FORM = {
    "their_roster_id": "3",
    "give": "a",
    "get": "x",
    "my_drops": "",
    "their_drops": "",
    "returns": "x:2027-01-09",
    "start_week": "11",
}


class FakeQueue:
    def __init__(self, *, broken: bool = False) -> None:
        self.bodies: list[str] = []
        self.broken = broken

    async def send(self, body: str, **options: object) -> None:
        if self.broken:
            raise RuntimeError("queue unavailable")
        assert options == {"contentType": "text"}
        self.bodies.append(body)


@pytest.fixture
def env() -> SimpleNamespace:
    database = FakeD1()
    asyncio.run(database.exec(MIGRATION.read_text()))
    return SimpleNamespace(
        MANAGER_ACCESS_KEY=SECRET,
        SLEEPER_LEAGUE_ID="L",
        SLEEPER_USER_ID="U",
        sleeper_manager_state=database,
        TRADE_QUEUE=FakeQueue(),
    )


def _get(env: SimpleNamespace, path: str, sources: FakeSources | None = None) -> FormPage:
    return asyncio.run(manage(owner_request(path), env, sources or FakeSources(), now=SESSION_TIME))


def _post(
    env: SimpleNamespace, sources: FakeSources | None = None, **changes: str | None
) -> FormPage:
    session = issue_session(SECRET, SESSION_TIME)
    values = {"csrf": csrf_proof(SECRET, session), **FORM, **changes}
    trade = owner_request(
        "/manage/trade",
        method="POST",
        values={name: value for name, value in values.items() if value is not None},
        session=session,
    )
    return asyncio.run(manage(trade, env, sources or FakeSources(), now=SESSION_TIME))


@pytest.mark.parametrize("path", ("/manage/trade-setup", "/manage/trades", "/manage/league-trades"))
def test_signed_out_reads_get_the_login_document(env: SimpleNamespace, path: str) -> None:
    signed_out = form_request()
    signed_out.url = "https://worker.test" + path
    sources = FakeSources()

    response = asyncio.run(manage(signed_out, env, sources, now=SESSION_TIME))

    assert response.status == 403
    assert response.data == {"status": "login", "rejected": False}
    assert "Dončić" not in response.body
    assert sources.urls == []


def test_setup_lists_every_team_with_the_owner_marked(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.catalog["a"]["injury_status"] = "Out"

    data = _get(env, "/manage/trade-setup", sources).data

    assert (data["status"], data["week"], data["last_start_week"], data["me"]) == (
        "trade_setup",
        10,
        21,
        6,
    )
    mine, theirs = data["teams"]  # type: ignore[misc]
    assert (mine["roster_id"], mine["name"], theirs["name"]) == (6, "My Team", "them")
    assert mine["players"][0] == {
        "id": "a",
        "name": "Luka Dončić",
        "positions": ["PG"],
        "nba_team": "DEN",
        "injury_status": "Out",
        "reserve": False,
    }
    assert mine["players"][-1]["reserve"] is True


def test_setup_reports_an_unavailable_league(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.failing = "/rosters"

    response = _get(env, "/manage/trade-setup", sources)

    assert (response.status, response.data["title"]) == (503, "League unavailable")


def test_setup_starts_the_container_early(env: SimpleNamespace) -> None:
    _get(env, "/manage/trade-setup")
    _get(env, "/manage/trades")

    assert env.TRADE_QUEUE.bodies == ["warm"]
    assert _get(env, "/manage/trades").data["analyses"] == []


@pytest.mark.parametrize("queue", (FakeQueue(broken=True), None))
def test_setup_works_when_the_container_cannot_start(
    env: SimpleNamespace, queue: FakeQueue | None
) -> None:
    env.TRADE_QUEUE = queue

    assert _get(env, "/manage/trade-setup").status == 200


def test_post_queues_the_analysis_and_returns_the_list(env: SimpleNamespace) -> None:
    response = _post(env)

    assert response.status == 200
    assert response.data["status"] == "trades"
    (analysis,) = response.data["analyses"]  # type: ignore[misc]
    assert analysis["state"] == "queued"
    assert analysis["request"]["returns"] == {"x": "2027-01-09"}
    assert env.TRADE_QUEUE.bodies == [analysis["id"]]
    assert _get(env, "/manage/trades").data == response.data
    assert '"L"' not in json.dumps(response.data)


def test_repeat_post_does_not_queue_twice(env: SimpleNamespace) -> None:
    first, second = _post(env), _post(env)

    assert first.data == second.data
    assert len(env.TRADE_QUEUE.bodies) == 1


def test_league_and_user_come_from_the_environment(env: SimpleNamespace) -> None:
    _post(env, league_id="evil", user_id="evil")

    row = env.sleeper_manager_state.connection.execute("SELECT * FROM trade_analyses").fetchone()
    stored = json.loads(row["request_json"])
    assert (stored["league_id"], stored["user_id"]) == ("L", "U")


@pytest.mark.parametrize("queue", (FakeQueue(broken=True), None))
def test_failed_enqueue_marks_the_analysis_failed(
    env: SimpleNamespace, queue: FakeQueue | None
) -> None:
    env.TRADE_QUEUE = queue

    (analysis,) = _post(env).data["analyses"]  # type: ignore[misc]

    assert (analysis["state"], analysis["error"]) == ("failed", "not_queued")


@pytest.mark.parametrize(
    "changes",
    (
        {"give": ""},
        {"get": ""},
        {"get": "a"},
        {"give": "a,a"},
        {"give": ",".join(str(number) for number in range(9))},
        {"start_week": "10"},
        {"start_week": "22"},
        {"start_week": "soon"},
        {"their_roster_id": None},
        {"returns": "x"},
        {"returns": "x:2027-13-01"},
    ),
)
def test_unusable_trade_is_rejected_without_a_row(
    env: SimpleNamespace, changes: dict[str, str | None]
) -> None:
    response = _post(env, **changes)

    assert response.status == 400
    assert response.data["status"] == "message"
    assert env.TRADE_QUEUE.bodies == []
    assert _get(env, "/manage/trades").data["analyses"] == []


def test_post_needs_the_csrf_proof(env: SimpleNamespace) -> None:
    assert _post(env, csrf="wrong").status == 403
    assert env.TRADE_QUEUE.bodies == []


@pytest.mark.parametrize(
    ("path", "method"),
    (("/manage/trade", "GET"), ("/manage/trades", "POST"), ("/manage/trade-setup", "POST")),
)
def test_other_methods_are_not_allowed(env: SimpleNamespace, path: str, method: str) -> None:
    session = issue_session(SECRET, SESSION_TIME)
    call = owner_request(
        path, method=method, values={"csrf": csrf_proof(SECRET, session)}, session=session
    )

    assert asyncio.run(manage(call, env, FakeSources(), now=SESSION_TIME)).status == 405


def test_history_lists_completed_deals_once_with_each_teams_package(env: SimpleNamespace) -> None:
    sources = FakeSources()
    trade = {
        "transaction_id": "old",
        "type": "trade",
        "status": "complete",
        "leg": 1,
        "status_updated": 100,
        "roster_ids": [3, 6, 7],
        "adds": {"x": 6, "a": 7, "b": 3},
        "drops": {"x": 3, "a": 6, "b": 7, "release": 7},
        "creator": "private",
    }
    sources.transactions = {
        1: [trade, {**trade, "status": "pending"}, {**trade, "status": "failed"}],
        2: [trade, {**trade, "type": "free_agent", "transaction_id": "skip"}],
        10: [
            {
                **trade,
                "transaction_id": "new",
                "leg": 10,
                "status_updated": 200,
                "roster_ids": [3, 6],
                "adds": {"x": 3},
                "drops": {"x": 6},
                "draft_picks": [{}],
            }
        ],
    }

    data = _get(env, "/manage/league-trades", sources).data

    assert data["status"] == "league_trades"
    newest, older = json.loads(json.dumps(data["trades"]))
    assert newest["id"] == "new" and newest["other_assets"]
    assert newest["sides"][0] == {"roster_id": 3, "give": [], "get": ["x"]}
    assert older["week"] == 1 and older["names"]["a"] == "Luka Dončić"
    assert older["sides"][2] == {"roster_id": 7, "give": ["b"], "get": ["a"]}
    assert "private" not in json.dumps(data)
    assert env.TRADE_QUEUE.bodies == []


def test_history_failure_does_not_prevent_manual_offers(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.failing = "/transactions/4"
    assert _get(env, "/manage/league-trades", sources).status == 503
    assert _get(env, "/manage/trade-setup", sources).status == 200


def test_history_rejects_unverified_sender(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.transactions[1] = [
        {
            "transaction_id": "broken",
            "type": "trade",
            "status": "complete",
            "leg": 1,
            "status_updated": 100,
            "roster_ids": [3, 6],
            "adds": {"a": 3},
        }
    ]
    assert _get(env, "/manage/league-trades", sources).status == 503


def test_replays_are_saved_separately_from_identical_offers(env: SimpleNamespace) -> None:
    _post(env)
    result = _post(env, transaction_id="T", trade_week="5", perspective="6")
    assert len(env.TRADE_QUEUE.bodies) == 2
    requests = [item["request"] for item in result.data["analyses"]]  # type: ignore[attr-defined]
    assert any(r.get("replay") == {"id": "T", "week": 5, "roster_id": 6} for r in requests)


def test_replay_requires_complete_reference_and_original_drops(env: SimpleNamespace) -> None:
    assert _post(env, transaction_id="T").status == 400
    assert (
        _post(env, transaction_id="T", trade_week="5", perspective="6", my_drops="b").status == 400
    )
    assert env.TRADE_QUEUE.bodies == []
