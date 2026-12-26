"""The commissioner's usage pages read saved runs and never start anything."""

import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.trades.models import parse_trade_request, trade_payload
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.test_trade_routes import _call
from tests.sleeper_manager.cloudflare.test_trade_routes import env as env
from tests.sleeper_manager.cloudflare.test_trade_routes import finder as finder
from tests.sleeper_manager.persistence.test_manager_store import NOW
from tests.sleeper_manager.trades.fake_sources import FakeSources
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request as trade_request

PATHS = ("/manage/analytics?range=week", "/manage/runs", "/manage/run?id=" + "0" * 32)
OFFER = trade_payload(trade_request(my_roster_id=6))
SEARCH = trade_payload(parse_trade_request(FINDER))
SIDES = [
    {"roster_id": 6, "give": ["a"], "get": ["x"], "drops": []},
    {"roster_id": 3, "give": ["x"], "get": ["z"], "drops": []},
    {"roster_id": 7, "give": ["z"], "get": ["a"], "drops": []},
]
MULTI = {**OFFER, "mode": "multi", "sides": SIDES}


def _run(
    env: SimpleNamespace,
    member_id: str | None,
    minutes_ago: float = 0,
    *,
    request: dict[str, object] = OFFER,
    status: str = "done",
    result: object = None,
    error: str | None = None,
    roster_id: int = 3,
    seconds: float | None = 20,
) -> str:
    """Save one finished analysis that waited five seconds, and who ran it."""
    analysis_id, asked = uuid4().hex, NOW - timedelta(minutes=minutes_ago)
    began = asked + timedelta(seconds=5)
    ended = None if seconds is None else (began + timedelta(seconds=seconds)).isoformat()
    connection = env.sleeper_manager_state.connection
    connection.execute(
        "INSERT INTO trade_analyses VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            analysis_id,
            "L",
            "hash",
            json.dumps(request),
            status,
            None if result is None else json.dumps(result),
            error,
            asked.isoformat(),
            began.isoformat(),
            ended,
        ),
    )
    if member_id is not None:
        tool = "search" if request.get("mode") == "finder" else "offer"
        connection.execute(
            "INSERT INTO trade_runs VALUES (?,?,?,?,1,?)",
            (member_id, analysis_id, tool, roster_id, asked.isoformat()),
        )
    connection.commit()
    return analysis_id


def _result(change: float) -> dict[str, object]:
    return {"periods": [{"key": "next_two", "change": -9}, {"key": "all", "change": change}]}


def _runs(env: SimpleNamespace, query: str = "", sources: FakeSources | None = None) -> Any:
    reply = _call(env, "/manage/runs" + query, sources)
    assert reply.status == 200
    return reply.data


def _summary(env: SimpleNamespace, name: str = "week") -> Any:
    reply = _call(env, f"/manage/analytics?range={name}")
    assert reply.status == 200
    return reply.data


@pytest.mark.parametrize("path", PATHS)
def test_analytics_are_for_the_commissioner(env: SimpleNamespace, path: str) -> None:
    _, cookie = add_member(env.sleeper_manager_state, finder=True)

    assert _call(env, path, cookie="").status == 401
    assert _call(env, path, cookie=cookie).status == 403
    assert _call(env, path, method="POST").status == 405


@pytest.mark.parametrize(
    "path",
    [
        "/manage/analytics",
        "/manage/analytics?range=month",
        "/manage/runs?tool=values",
        "/manage/runs?page=-1",
        "/manage/runs?page=x",
        "/manage/runs?page=99999999999999999999",
        "/manage/run",
        "/manage/run?id=short",
        "/manage/run?id=" + "A" * 32,
    ],
)
def test_unknown_questions_are_refused(env: SimpleNamespace, path: str) -> None:
    assert _call(env, path).status == 400


def test_nothing_run_still_answers(env: SimpleNamespace) -> None:
    summary = _summary(env)

    assert (summary["status"], summary["range"], summary["offers"]) == ("analytics", "week", 0)
    assert summary["timezone"] == "America/Chicago"
    assert _runs(env) == {"status": "runs", "runs": [], "people": [], "more": False}


def test_summary_covers_the_range_with_named_players(env: SimpleNamespace) -> None:
    env.TIMEZONE = "America/Denver"
    sam, _ = add_member(env.sleeper_manager_state)
    _run(env, sam)
    _run(env, sam, 1, request={**SEARCH, "my_roster_id": 3, "get": ["a"]}, seconds=60)
    _run(env, sam, 60 * 24 * 7, status="failed", error="crashed")

    week, season = _summary(env), _summary(env, "season")

    assert week["timezone"] == "America/Denver"
    assert (week["offers"], week["searches"], week["failed"]) == (1, 1, 0)
    assert week["compute_seconds"] == pytest.approx(80)
    assert (season["offers"], season["failed"]) == (2, 1)
    (person,) = week["people"]
    assert (person["id"], person["name"]) == (sam, "them")
    assert week["wanted"] == [{"id": "a", "name": "Luka Dončić", "people": 1, "times": 2}]
    (failure,) = season["failures"]
    assert (failure["reason"], failure["give"]) == ("crashed", [{"id": "a", "name": "Luka Dončić"}])


def test_value_updates_have_their_own_time(env: SimpleNamespace) -> None:
    """Updates from before anyone had an account are left out, like older offers."""
    values: dict[str, object] = {"schema": 1, "mode": "league_values"}
    env.sleeper_manager_state.connection.execute(
        "UPDATE members SET created_at=?", ((NOW - timedelta(days=20)).isoformat(),)
    )
    _run(env, None, request=values, seconds=30)
    _run(env, None, 60 * 24 * 10, request=values, seconds=12)
    _run(env, None, 60 * 24 * 30, request=values, seconds=500)
    _run(env, None, 1, request=values, status="running", seconds=None)

    week, season = _summary(env), _summary(env, "season")

    assert week["value_seconds"] == week["compute_seconds"] == pytest.approx(30, abs=0.1)
    assert season["value_seconds"] == pytest.approx(42, abs=0.1)
    assert week["offers"] == 0 and _runs(env)["runs"] == []


def test_runs_say_who_when_and_how_it_went(env: SimpleNamespace) -> None:
    sam, _ = add_member(env.sleeper_manager_state)
    (owner,) = env.sleeper_manager_state.connection.execute(
        "SELECT member_id FROM members WHERE role='commissioner'"
    ).fetchone()
    offer = _run(env, sam, 0, result=_result(4.1))
    _run(env, sam, 1, request=SEARCH, result={"offers": [{}] * 6})
    _run(env, owner, 2, result={"error": {"code": "roster_changed"}})
    grades = [{"roster_id": 6, **_result(1)}, {"roster_id": 3, **_result(-2.5)}]
    _run(env, sam, 3, request=MULTI, result={"grades": grades})
    _run(env, sam, 4, request=MULTI, result={"grades": grades}, roster_id=9)
    _run(env, sam, 5, status="failed", error="crashed")

    data = _runs(env)

    runs = data["runs"]
    assert runs[0] == {
        "id": offer,
        "name": "them",
        "you": False,
        "tool": "offer",
        "ran_at": NOW.isoformat(),
        "state": "done",
        "error": None,
        "teams": 2,
        "give": [{"id": "a", "name": "Luka Dončić"}],
        "get": [{"id": "x", "name": "Jaren Jackson Jr."}],
        "outcome": {"change": 4.1},
    }
    assert [run["outcome"] for run in runs[1:]] == [
        {"deals": 6},
        {"refused": True},
        {"change": -2.5},
        None,
        None,
    ]
    assert (runs[2]["name"], runs[2]["you"]) == ("my team", True)
    assert (runs[3]["teams"], runs[3]["give"], runs[3]["get"]) == (3, [], [])
    assert (runs[5]["state"], runs[5]["error"]) == ("failed", "crashed")
    assert data["people"] == [{"id": owner, "name": "my team"}, {"id": sam, "name": "them"}]


def test_run_list_shows_25_at_a_time_and_filters_combine(env: SimpleNamespace) -> None:
    sam, _ = add_member(env.sleeper_manager_state)
    ana, _ = add_member(env.sleeper_manager_state, team="W", name="others")
    ids = [_run(env, sam, minute) for minute in range(25)]
    search = _run(env, ana, 30, request=SEARCH)

    first, second = _runs(env), _runs(env, "?page=1")

    assert ([run["id"] for run in first["runs"]], first["more"]) == (ids, True)
    assert ([run["id"] for run in second["runs"]], second["more"]) == ([search], False)
    assert [run["id"] for run in _runs(env, f"?member={ana}&tool=search")["runs"]] == [search]
    assert _runs(env, f"?member={ana}&tool=offer")["runs"] == []
    assert _runs(env, f"?member={sam}&tool=offer")["more"] is False
    assert _runs(env, "?member=unknown")["runs"] == []


def test_abandoned_jobs_count_and_list_as_failed(env: SimpleNamespace) -> None:
    sam, _ = add_member(env.sleeper_manager_state)
    _run(env, sam, 11, status="running", seconds=None)

    summary = _summary(env)
    (run,) = _runs(env)["runs"]

    assert (summary["failed"], summary["compute_seconds"]) == (1, 0)
    assert summary["failures"][0]["reason"] == "timed_out"
    assert (run["state"], run["error"]) == ("failed", "timed_out")


def test_sleeper_being_down_only_hides_names(env: SimpleNamespace) -> None:
    sam, _ = add_member(env.sleeper_manager_state)
    _run(env, sam)
    sources = FakeSources()
    sources.failing = "/players/nba"

    (run,) = _runs(env, sources=sources)["runs"]

    assert run["give"] == [{"id": "a", "name": "Player a"}]
    assert _call(env, PATHS[0], sources).status == 200


def test_runs_before_accounts_are_absent(env: SimpleNamespace) -> None:
    _run(env, None)

    assert _runs(env)["runs"] == []
    assert _summary(env, "season")["offers"] == 0


def _saved(env: SimpleNamespace) -> list[tuple[Any, ...]]:
    connection = env.sleeper_manager_state.connection
    return [
        tuple(row)
        for table in ("trade_analyses", "trade_runs")
        for row in connection.execute(f"SELECT * FROM {table}").fetchall()
    ]


def test_opening_a_run_starts_nothing(finder: SimpleNamespace) -> None:
    sam, _ = add_member(finder.sleeper_manager_state)
    offer = _run(finder, sam, result=_result(4.1))
    search = _run(finder, sam, 1, request=SEARCH, status="running", seconds=None)
    before, sources = _saved(finder), FakeSources()

    opened: list[FormPage] = [
        _call(finder, f"/manage/run?id={one}", sources) for one in (offer, search)
    ]

    first, second = (reply.data for reply in opened)
    by = [{"name": "them", "you": False, "ran_at": NOW.isoformat()}]
    assert (first["status"], first["tool"], first["by"]) == ("run", "offer", by)
    analysis: Any = first["analysis"]
    assert (analysis["id"], analysis["state"]) == (offer, "done")
    assert (analysis["request"]["my_roster_id"], analysis["result"]) == (6, _result(4.1))
    job: Any = second["search"]
    assert (second["tool"], job["id"], job["state"]) == ("search", search, "running")
    assert job["request"]["give"] == SEARCH["give"]
    assert "user_id" not in job["request"] and "league_id" not in analysis["request"]
    assert _saved(finder) == before and sources.urls == []
    assert finder.TRADE_QUEUE.bodies == finder.TRADE_FINDER_QUEUE.bodies == []


def test_unknown_runs_are_not_found(env: SimpleNamespace) -> None:
    prices = _run(env, None, request={"schema": 1, "mode": "league_values"})

    for analysis_id in ("0" * 32, prices):
        assert _call(env, f"/manage/run?id={analysis_id}").status == 404
    offer = _run(env, None)
    env.SLEEPER_LEAGUE_ID = "other"
    assert _call(env, f"/manage/run?id={offer}").status == 404


def test_unreadable_storage_is_reported(env: SimpleNamespace) -> None:
    env.sleeper_manager_state.connection.execute("DROP TABLE trade_runs")

    for path in PATHS[:2]:
        assert _call(env, path).status == 503
