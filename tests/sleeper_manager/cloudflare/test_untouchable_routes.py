"""Members mark their own players, and every search follows everyone's saved marks."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from sleeper_manager.cloudflare import untouchable_routes
from sleeper_manager.cloudflare.form_pages import FormPage
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.test_trade_access import sources as sources
from tests.sleeper_manager.cloudflare.test_trade_routes import _call, _find, _get, _post
from tests.sleeper_manager.cloudflare.test_trade_routes import env as env
from tests.sleeper_manager.cloudflare.test_trade_routes import finder as finder
from tests.sleeper_manager.trades.fake_sources import FakeResponse, FakeSources

MARK = "/manage/untouchables"


def _mark(
    env: SimpleNamespace,
    player: str,
    untouchable: str = "true",
    sources: FakeSources | None = None,
    *,
    cookie: str | None = None,
) -> FormPage:
    values = {"player": player, "untouchable": untouchable}
    return _call(env, MARK, sources, method="POST", values=values, cookie=cookie)


def _join(env: SimpleNamespace, team: str = "V", name: str = "them") -> str:
    return add_member(env.sleeper_manager_state, team=team, name=name)[1]


def _shown(env: SimpleNamespace, sources: FakeSources | None = None) -> dict[str, bool]:
    """Each rostered player and whether the commissioner's setup calls him untouchable."""
    teams: Any = _get(env, "/manage/trade-setup", sources).data["teams"]
    return {p["id"]: p["untouchable"] for team in teams for p in team["players"]}


def _listing(player: str, roster_id: int) -> dict[str, Any]:
    return {"player_id": player, "settings": {"otb": roster_id, "otb_added_at": 1798422224337}}


def _on_block(env: SimpleNamespace, sources: FakeSources) -> tuple[object, set[str]]:
    """Whether setup has the trade block, and who it says is on it."""
    reply = _get(env, "/manage/trade-setup", sources)
    assert reply.status == 200
    teams: Any = reply.data["teams"]
    listed = {p["id"] for team in teams for p in team["players"] if p["on_block"]}
    return reply.data["trade_block"], listed


def _rows(env: SimpleNamespace, table: str) -> list[dict[str, Any]]:
    rows = env.sleeper_manager_state.connection.execute(f"SELECT * FROM {table}").fetchall()
    return [dict(row) for row in rows]


def _searched(env: SimpleNamespace) -> dict[str, Any]:
    (row,) = _rows(env, "trade_analyses")
    request: dict[str, Any] = json.loads(row["request_json"])
    return request


def test_a_mark_reaches_everyones_setup(env: SimpleNamespace) -> None:
    reply = _mark(env, "x", cookie=_join(env))

    assert (reply.status, reply.data) == (200, {"status": "untouchables", "players": ["x"]})
    assert _shown(env) == {"a": False, "b": False, "c": False, "x": True, "y": False}


def test_a_save_answers_with_every_mark_left(env: SimpleNamespace) -> None:
    _mark(env, "b")

    assert _mark(env, "a").data["players"] == ["a", "b"]
    assert _mark(env, "b", "false").data["players"] == ["a"]


def test_an_injured_reserve_player_can_be_marked(env: SimpleNamespace) -> None:
    assert _mark(env, "c").status == 200
    assert _shown(env)["c"] is True


def test_a_traded_player_is_not_untouchable_anymore(env: SimpleNamespace) -> None:
    sources = FakeSources()
    _mark(env, "x", cookie=_join(env))
    sources.rosters[0]["players"].append("x")
    sources.rosters[1]["players"].remove("x")

    assert not any(_shown(env, sources).values())


@pytest.mark.parametrize(
    ("values", "status"),
    [
        ({"player": "x", "untouchable": "true"}, 409),
        ({"player": "f1", "untouchable": "true"}, 409),
        ({"untouchable": "true"}, 400),
        ({"player": "a", "untouchable": "yes"}, 400),
        ({"player": "a"}, 400),
    ],
)
def test_unusable_marks_are_refused(
    env: SimpleNamespace, values: dict[str, str], status: int
) -> None:
    reply = _call(env, MARK, method="POST", values=values)

    assert (reply.status, reply.data["status"]) == (status, "message")
    assert _rows(env, "untouchables") == []


def test_marks_need_an_approved_member_on_the_apps_own_page(env: SimpleNamespace) -> None:
    pending = add_member(env.sleeper_manager_state, status="pending")[1]
    values = {"player": "a", "untouchable": "true"}

    foreign = _call(env, MARK, method="POST", origin="https://evil.test", values=values)

    assert foreign.status == 403
    assert _mark(env, "x", cookie=pending).status == 403
    assert _mark(env, "a", cookie="").status == 401
    assert _call(env, MARK).status == 405
    assert _rows(env, "untouchables") == []


def test_a_mark_is_not_saved_while_sleeper_is_down(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.failing = "/rosters"

    reply = _mark(env, "a", sources=sources)

    assert reply.status == 503
    assert reply.data["title"] == "Untouchables not saved"
    assert reply.data["message"] == "Try again shortly."
    assert _rows(env, "untouchables") == []


def test_a_member_without_a_team_cannot_mark(env: SimpleNamespace) -> None:
    reply = _mark(env, "x", cookie=_join(env, team="gone"))

    assert (reply.status, reply.data["title"]) == (403, "No team")


def test_searches_use_saved_marks_not_the_browsers(finder: SimpleNamespace) -> None:
    _mark(finder, "b")
    _mark(finder, "x", cookie=_join(finder))

    assert _find(finder, give="a", protected="a", off_limits="y").status == 200

    request = _searched(finder)
    assert (request["protected"], request["off_limits"]) == (["b"], ["x"])


def test_a_search_for_another_team_uses_its_marks(finder: SimpleNamespace) -> None:
    _mark(finder, "b")
    _mark(finder, "x", cookie=_join(finder))

    _find(finder, my_roster_id="3", give="y")

    request = _searched(finder)
    assert (request["protected"], request["off_limits"]) == (["x"], ["b"])


def test_only_searched_teams_marks_are_sent(finder: SimpleNamespace, sources: FakeSources) -> None:
    _mark(finder, "x", sources=sources, cookie=_join(finder))
    _mark(finder, "f1", sources=sources, cookie=_join(finder, "W", "others"))

    _find(finder, sources, their_roster_id="3")

    assert _searched(finder)["off_limits"] == ["x"]


@pytest.mark.parametrize("picks", [{"give": "b"}, {"get": "x", "their_roster_id": "3"}])
def test_an_untouchable_pick_is_refused(finder: SimpleNamespace, picks: dict[str, str]) -> None:
    _mark(finder, "b")
    _mark(finder, "x", cookie=_join(finder))

    reply = _find(finder, **picks)

    assert reply.status == 400
    assert reply.data["message"] == ("One of those players is now untouchable. Reload the rosters.")
    assert _rows(finder, "trade_analyses") == finder.TRADE_FINDER_QUEUE.bodies == []


def test_changing_a_mark_starts_a_new_search(finder: SimpleNamespace) -> None:
    first = _find(finder).data["id"]
    _mark(finder, "b")
    second = _find(finder).data["id"]
    _mark(finder, "b", "false")

    assert second != first
    assert _find(finder).data["id"] == first


def test_unreadable_marks_stop_the_page_and_the_search(finder: SimpleNamespace) -> None:
    finder.sleeper_manager_state.connection.execute("DROP TABLE untouchables")

    assert _get(finder, "/manage/trade-setup").status == 503
    assert _find(finder).status == 503
    assert finder.TRADE_FINDER_QUEUE.bodies == []
    assert _mark(finder, "a").status == 503


def test_an_untouchable_player_can_still_be_in_an_offer(env: SimpleNamespace) -> None:
    _mark(env, "a")

    assert _post(env).status == 200
    assert len(env.TRADE_QUEUE.bodies) == 1


def test_a_listing_counts_only_while_that_team_has_the_player(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.trade_block = [_listing("x", 3), _listing("y", 6), _listing("f1", 3)]

    assert _on_block(env, sources) == (True, {"x"})


def test_setup_works_without_sleepers_trade_block(env: SimpleNamespace) -> None:
    failing, malformed = FakeSources(), FakeSources()
    failing.trade_block = [_listing("x", 3)]
    failing.failing = "/graphql"
    malformed.trade_block = [_listing("x", 3), {"settings": {}}]

    assert _on_block(env, failing) == (False, set())
    assert _on_block(env, malformed) == (False, set())


def test_setup_does_not_wait_long_for_the_trade_block(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    class SlowBlock(FakeSources):
        async def __call__(self, url: str, **options: object) -> FakeResponse:
            if url.endswith("/graphql"):
                await asyncio.sleep(30)
            return await super().__call__(url, **options)

    monkeypatch.setattr(untouchable_routes, "TRADE_BLOCK_WAIT", 0.01)

    assert _on_block(env, SlowBlock()) == (False, set())


def test_a_search_can_add_only_players_on_the_trade_block(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    _mark(finder, "y", cookie=_join(finder))
    sources.trade_block = [
        _listing("x", 3),
        _listing("y", 3),
        _listing("f1", 7),
        _listing("a", 6),
        _listing("b", 3),
    ]

    assert _find(finder, sources, on_block_only="true").status == 200
    assert _searched(finder)["on_block"] == ["f1", "x"]


def test_only_the_searched_teams_listings_are_sent(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    sources.trade_block = [_listing("x", 3), _listing("f1", 7)]

    _find(finder, sources, on_block_only="true", their_roster_id="3")

    assert _searched(finder)["on_block"] == ["x"]


@pytest.mark.parametrize("setting", [None, "false"])
def test_an_ordinary_search_never_asks_for_the_trade_block(
    finder: SimpleNamespace, sources: FakeSources, setting: str | None
) -> None:
    _find(finder, sources, on_block_only=setting, on_block="x")

    assert _searched(finder)["on_block"] is None
    assert not any(url.endswith("/graphql") for url in sources.urls)


def _refused_search(env: SimpleNamespace, sources: FakeSources, **changes: str | None) -> object:
    reply = _find(env, sources, **{"on_block_only": "true", **changes})
    assert reply.status == 400
    assert _rows(env, "trade_analyses") == env.TRADE_FINDER_QUEUE.bodies == []
    return reply.data["message"]


def test_a_limited_search_needs_sleepers_answer(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    sources.failing = "/graphql"

    assert _refused_search(finder, sources) == (
        "Sleeper's trade block is unavailable. Try again, or turn off that setting."
    )


def test_a_limited_search_needs_someone_to_add(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    empty = "No one on the trade block matches this search."
    _mark(finder, "x", cookie=_join(finder))
    sources.trade_block = [_listing("x", 3), _listing("y", 6)]

    assert _refused_search(finder, sources) == empty

    targeted = _find(finder, sources, on_block_only="true", get="y", their_roster_id="3")
    assert targeted.status == 200
    assert _searched(finder)["on_block"] == []


def test_an_unclear_trade_block_setting_is_refused(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    assert _refused_search(finder, sources, on_block_only="yes")
