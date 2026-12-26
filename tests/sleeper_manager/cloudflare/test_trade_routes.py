"""Anyone can read rosters or analyze an offer; only the signed-in owner can search."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.cloudflare.manager_auth import COOKIE_NAME, issue_session
from sleeper_manager.cloudflare.manager_routes import manage
from tests.sleeper_manager.cloudflare.form_request_support import request as form_request
from tests.sleeper_manager.cloudflare.test_manager_controls import SECRET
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


def _call(
    env: SimpleNamespace,
    path: str,
    sources: FakeSources | None = None,
    *,
    method: str = "GET",
    origin: str = "https://worker.test",
    values: dict[str, str] | None = None,
    cookie: str = "",
) -> FormPage:
    call = form_request(method, origin, values)
    call.headers["cookie"] = cookie
    call.url = "https://worker.test" + path
    return asyncio.run(manage(call, env, sources or FakeSources(), now=SESSION_TIME))


def _get(env: SimpleNamespace, path: str, sources: FakeSources | None = None) -> FormPage:
    return _call(env, path, sources)


def _post(
    env: SimpleNamespace, sources: FakeSources | None = None, **changes: str | None
) -> FormPage:
    values = {name: value for name, value in {**FORM, **changes}.items() if value is not None}
    return _call(env, "/manage/trade", sources, method="POST", values=values)


def test_trades_work_before_an_owner_key_is_configured(env: SimpleNamespace) -> None:
    env.MANAGER_ACCESS_KEY = ""

    assert _get(env, "/manage/trade-setup").status == 200
    assert _post(env).status == 200


def test_opening_trades_leaves_owner_controls_locked(env: SimpleNamespace) -> None:
    session = _get(env, "/manage").data
    override = _call(env, "/manage/override", method="POST", values={"action": "lockable"})

    assert (session["signed_in"], session["csrf"]) == (False, None)
    assert override.status == 403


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


def test_game_log_scores_one_players_season(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.stats = {1: [sources.game("a", 1, "2026-10-21", 41.0)]}

    response = _get(env, "/manage/game-log?player=a", sources)

    assert response.status == 200
    assert (response.data["status"], response.data["player"]) == ("game_log", "a")
    (game,) = response.data["games"]  # type: ignore[misc]
    assert (game["date"], game["played"]["fantasy"]) == ("2026-10-21", 41.0)
    assert any("/player/a?" in url and "season=2026" in url for url in sources.urls)


@pytest.mark.parametrize("query", ("", "?player=", "?player=../league/L", "?player=" + "1" * 21))
def test_game_log_needs_a_player_id(env: SimpleNamespace, query: str) -> None:
    sources = FakeSources()

    assert _get(env, "/manage/game-log" + query, sources).status == 400
    assert sources.urls == []


def test_game_log_reports_unavailable_stats(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.failing = "/stats/nba/player/"

    response = _get(env, "/manage/game-log?player=a", sources)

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


def test_post_can_name_another_first_team(env: SimpleNamespace) -> None:
    swapped = {"my_roster_id": "3", "their_roster_id": "6", "give": "x", "get": "a"}

    (analysis,) = _post(env, **swapped).data["analyses"]  # type: ignore[misc]

    assert analysis["request"]["my_roster_id"] == 3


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
        {"my_roster_id": "3"},
        {"my_roster_id": "0"},
        {"my_roster_id": "soon"},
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


def test_post_must_come_from_the_app(env: SimpleNamespace) -> None:
    response = _call(env, "/manage/trade", method="POST", origin="https://evil.test", values=FORM)

    assert response.status == 403
    assert env.TRADE_QUEUE.bodies == []


@pytest.mark.parametrize(
    ("path", "method"),
    (
        ("/manage/trade", "GET"),
        ("/manage/trades", "POST"),
        ("/manage/trade-setup", "POST"),
        ("/manage/trade-finder", "POST"),
    ),
)
def test_other_methods_are_not_allowed(env: SimpleNamespace, path: str, method: str) -> None:
    assert _call(env, path, method=method).status == 405


def test_league_prices_share_the_queue_but_never_replace_offers(env: SimpleNamespace) -> None:
    assert _get(env, "/manage/league-trades").data["state"] == "empty"
    _post(env)
    prices = _post(env, mode="league_values")
    assert prices.data == {"status": "league_trades", "state": "queued", "result": None}
    assert _post(env, mode="league_values").data == prices.data
    assert len(env.TRADE_QUEUE.bodies) == 2
    assert len(_get(env, "/manage/trades").data["analyses"]) == 1
    env.sleeper_manager_state.connection.execute(
        "UPDATE trade_analyses SET status='done',result_json=? WHERE analysis_id=?",
        (json.dumps({"trades": []}), env.TRADE_QUEUE.bodies[-1]),
    )
    report = _get(env, "/manage/league-trades").data
    assert report == {
        "status": "league_trades",
        "state": "done",
        "result": {"trades": []},
        "saved_at": SESSION_TIME.isoformat(),
        "fresh_until": (SESSION_TIME + timedelta(minutes=10)).isoformat(),
    }
    assert _get(env, "/manage/trade-setup").data["league_report"] == report
    assert env.TRADE_QUEUE.bodies[2:] == ["warm"]
    env.SLEEPER_USER_ID = "other"
    assert _get(env, "/manage/league-trades").data["state"] == "empty"


def test_unreadable_cache_does_not_block_rosters(env: SimpleNamespace) -> None:
    env.sleeper_manager_state = None
    data = _get(env, "/manage/trade-setup").data
    assert data["status"] == "trade_setup"
    assert "league_report" not in data


def test_multi_offer_shares_recent_offers_and_deduplicates(env: SimpleNamespace) -> None:
    sides = [
        {"roster_id": 6, "give": ["a"], "get": ["x"], "drops": []},
        {"roster_id": 3, "give": ["x"], "get": ["z"], "drops": []},
        {"roster_id": 7, "give": ["z"], "get": ["a"], "drops": []},
    ]
    _post(env)
    for _ in range(2):
        response = _post(
            env, mode="multi", sides=json.dumps(sides), their_roster_id=None, give=None, get=None
        )
        assert response.status == 200
        newest, older = response.data["analyses"]  # type: ignore[misc]
        assert newest["request"] == {
            "mode": "multi",
            "sides": sides,
            "returns": {"x": "2027-01-09"},
            "start_week": 11,
        }
        assert older["request"]["give"] == ["a"]
        assert _get(env, "/manage/trades").data == response.data
    assert len(env.TRADE_QUEUE.bodies) == 2


@pytest.mark.parametrize("sides", ["{", "[]", "null", "[{}]", "[false]", '[{"roster_id":true}]'])
def test_bad_multi_form_cannot_fall_back_to_two_teams(env: SimpleNamespace, sides: str) -> None:
    assert _post(env, mode="multi", sides=sides).status == 400
    assert env.TRADE_QUEUE.bodies == []


FINDER_FORM = {
    "mode": "finder",
    "give": "a",
    "start_week": "11",
    "expand_give": "false",
    "expand_get": "true",
}


@pytest.fixture
def finder(env: SimpleNamespace) -> SimpleNamespace:
    env.TRADE_FINDER_ENABLED = "1"
    env.TRADE_FINDER_QUEUE = FakeQueue()
    return env


OWNER = f"{COOKIE_NAME}={issue_session(SECRET, SESSION_TIME)}"


def _owner_get(env: SimpleNamespace, path: str) -> FormPage:
    return _call(env, path, cookie=OWNER)


def _find(
    env: SimpleNamespace,
    sources: FakeSources | None = None,
    *,
    cookie: str = OWNER,
    **changes: str | None,
) -> FormPage:
    form = {k: v for k, v in {**FINDER_FORM, **changes}.items() if v is not None}
    return _call(env, "/manage/trade", sources, method="POST", values=form, cookie=cookie)


FORGED = f"{COOKIE_NAME}={issue_session('another key', SESSION_TIME)}"
EXPIRED = f"{COOKIE_NAME}={issue_session(SECRET, SESSION_TIME - timedelta(days=31))}"


@pytest.mark.parametrize("cookie", ["", FORGED, EXPIRED], ids=["none", "forged", "expired"])
def test_search_needs_the_owner_and_queues_nothing_without_one(
    finder: SimpleNamespace, cookie: str
) -> None:
    reply = _find(finder, cookie=cookie)

    assert (reply.status, reply.data) == (403, {"status": "login", "rejected": False})
    assert finder.TRADE_FINDER_QUEUE.bodies == []
    rows = finder.sleeper_manager_state.connection.execute("SELECT * FROM trade_analyses")
    assert rows.fetchall() == []


def test_saved_search_is_only_read_by_the_owner(finder: SimpleNamespace) -> None:
    path = f"/manage/trade-finder?id={_find(finder).data['id']}"

    assert _call(finder, path).status == 403
    assert _call(finder, path).data["status"] == "login"
    assert _call(finder, path, cookie=OWNER).status == 200


def test_search_stays_locked_without_a_configured_key(finder: SimpleNamespace) -> None:
    finder.MANAGER_ACCESS_KEY = ""
    unsigned = f"{COOKIE_NAME}={issue_session('', SESSION_TIME)}"

    assert _find(finder, cookie=unsigned).status == 403
    assert finder.TRADE_FINDER_QUEUE.bodies == []


def test_search_is_queued_apart_from_offers_and_polled_by_id(finder: SimpleNamespace) -> None:
    reply = _find(finder).data
    job_id = reply["id"]

    assert (reply["status"], reply["state"], reply["result"]) == ("trade_finder", "queued", None)
    assert finder.TRADE_FINDER_QUEUE.bodies == [job_id]
    assert finder.TRADE_QUEUE.bodies == []
    assert _owner_get(finder, f"/manage/trade-finder?id={job_id}").data == reply
    assert _get(finder, "/manage/trades").data["analyses"] == []
    assert _find(finder).data["id"] == job_id
    assert finder.TRADE_FINDER_QUEUE.bodies == [job_id]


def test_finished_search_is_returned_from_the_same_envelope(finder: SimpleNamespace) -> None:
    job_id = _find(finder).data["id"]
    result = {"schema": 1, "incomplete": False, "offers": []}
    finder.sleeper_manager_state.connection.execute(
        "UPDATE trade_analyses SET status='done',result_json=?", (json.dumps(result),)
    )

    reply = _find(finder).data

    assert (reply["id"], reply["state"], reply["result"]) == (job_id, "done", result)
    assert not {"league_id", "user_id", "request"} & set(reply)


def test_favoring_recent_games_starts_its_own_search(finder: SimpleNamespace) -> None:
    """A page loaded before the setting existed leaves it out."""
    older = _find(finder).data["id"]

    assert _find(finder, favor_recent="false").data["id"] == older
    assert _find(finder, favor_recent="true").data["id"] != older


def test_search_scope_comes_from_the_environment(finder: SimpleNamespace) -> None:
    _find(finder, league_id="other", user_id="other")

    row = finder.sleeper_manager_state.connection.execute(
        "SELECT league_id,request_json FROM trade_analyses"
    ).fetchone()
    assert row["league_id"] == "L"
    assert json.loads(row["request_json"])["user_id"] == "U"


@pytest.mark.parametrize(
    "changes",
    [
        {"give": None},
        {"expand_give": "yes"},
        {"expand_get": None},
        {"favor_recent": "yes"},
        {"start_week": "soon"},
        {"start_week": "10"},
        {"start_week": "22"},
        {"my_roster_id": "x"},
        {"their_roster_id": "x"},
        {"their_roster_id": "-3"},
        {"get": "x"},
        {"protected": "a"},
        {"give": "a,b,c,d"},
        {"returns": "x:2027-01-09"},
        {"my_drops": "b"},
    ],
)
def test_unusable_search_is_rejected_without_a_row(
    finder: SimpleNamespace, changes: dict[str, str | None]
) -> None:
    assert _find(finder, **changes).status == 400
    assert finder.TRADE_FINDER_QUEUE.bodies == []
    rows = finder.sleeper_manager_state.connection.execute("SELECT * FROM trade_analyses")
    assert rows.fetchall() == []


@pytest.mark.parametrize("enabled", [None, "0", "true"])
def test_disabled_search_queues_nothing_even_with_both_sides(
    finder: SimpleNamespace, enabled: str | None
) -> None:
    if enabled is None:
        del finder.TRADE_FINDER_ENABLED
    else:
        finder.TRADE_FINDER_ENABLED = enabled

    reply = _find(finder, get="x", their_roster_id="3", expand_get="false")

    assert reply.status == 400
    assert "unavailable" in str(reply.data["message"])
    assert finder.TRADE_FINDER_QUEUE.bodies == finder.TRADE_QUEUE.bodies == []
    assert _get(finder, "/manage/trades").data["analyses"] == []
    assert _get(finder, "/manage/trade-setup").data["finder_enabled"] is False


def test_saved_search_stays_readable_after_searches_are_disabled(finder: SimpleNamespace) -> None:
    job_id = _find(finder).data["id"]
    finder.TRADE_FINDER_ENABLED = "0"

    assert _owner_get(finder, f"/manage/trade-finder?id={job_id}").data["id"] == job_id


def test_setup_says_when_searches_are_enabled(finder: SimpleNamespace) -> None:
    assert _get(finder, "/manage/trade-setup").data["finder_enabled"] is True


@pytest.mark.parametrize(
    "query", ["", "?id=", "?id=short", "?id=" + "A" * 32, "?id=" + "a" * 33, "?id=" + "%27" * 32]
)
def test_search_needs_a_well_formed_id(finder: SimpleNamespace, query: str) -> None:
    assert _owner_get(finder, "/manage/trade-finder" + query).status == 400


def test_unknown_offer_or_foreign_ids_are_not_found(finder: SimpleNamespace) -> None:
    _post(finder)
    (offer_id,) = finder.TRADE_QUEUE.bodies
    job_id = _find(finder).data["id"]

    assert _owner_get(finder, "/manage/trade-finder?id=" + "0" * 32).status == 404
    assert _owner_get(finder, "/manage/trade-finder?id=" + offer_id).status == 404
    finder.SLEEPER_LEAGUE_ID = "other"
    assert _owner_get(finder, "/manage/trade-finder?id=" + job_id).status == 404


def test_search_that_cannot_be_queued_is_marked_failed(finder: SimpleNamespace) -> None:
    finder.TRADE_FINDER_QUEUE = FakeQueue(broken=True)

    reply = _find(finder).data

    assert (reply["state"], reply["error"]) == ("failed", "not_queued")


def test_search_must_come_from_the_app(finder: SimpleNamespace) -> None:
    reply = _call(
        finder,
        "/manage/trade",
        method="POST",
        origin="https://evil.test",
        values=FINDER_FORM,
        cookie=OWNER,
    )

    assert (reply.status, reply.data["status"]) == (403, "message")
    assert finder.TRADE_FINDER_QUEUE.bodies == []


def test_search_reports_an_unavailable_league(finder: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.failing = "/state/nba"

    assert _find(finder, sources).status == 503
    assert finder.TRADE_FINDER_QUEUE.bodies == []


def test_search_read_reports_an_unavailable_store(finder: SimpleNamespace) -> None:
    finder.sleeper_manager_state = None

    assert _owner_get(finder, "/manage/trade-finder?id=" + "a" * 32).status == 503
