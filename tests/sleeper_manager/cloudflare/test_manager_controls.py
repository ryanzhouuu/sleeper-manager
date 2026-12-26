"""Only the commissioner controls the dashboard, and each write needs the session's proof."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from sleeper_manager.cloudflare.access import COOKIE_NAME, csrf_proof
from sleeper_manager.cloudflare.manager_context import ManagerContext
from sleeper_manager.cloudflare.manager_routes import manage
from sleeper_manager.domain.lock_in import LockInOpportunityStatus
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.form_request_support import request
from tests.sleeper_manager.persistence.member_support import add_member_tables
from tests.sleeper_manager.persistence.test_manager_store import (
    NOW,
    _with_owner_actions,
    row,
)
from tests.sleeper_manager.persistence.test_manager_store import store as store

CHANGE_ID = "a" * 32


def proof(cookie):  # type: ignore[no-untyped-def]
    return csrf_proof(cookie.removeprefix(f"{COOKIE_NAME}="))


def owner_request(path="/manage", *, cookie, method="GET", values=None):  # type: ignore[no-untyped-def]
    req = request(method=method, values=values)
    req.url = "https://worker.test" + path
    req.headers["cookie"] = cookie
    return req


@pytest.fixture
def environment(store, monkeypatch):  # type: ignore[no-untyped-def]
    context = ManagerContext(
        "league", 1, 1, ("PF",), ("player",), {"player": "Player name"}, "America/Chicago"
    )

    async def load(*args):  # type: ignore[no-untyped-def]
        return context

    monkeypatch.setattr("sleeper_manager.cloudflare.manager_routes.load_manager_context", load)
    return SimpleNamespace(sleeper_manager_state=add_member_tables(store._database))


@pytest.fixture
def owner(environment):  # type: ignore[no-untyped-def]
    return add_member(
        environment.sleeper_manager_state, role="commissioner", team="U", name="my team"
    )[1]


SIGNED_OUT = {
    "status": "viewer",
    "signed_in": False,
    "name": None,
    "email": None,
    "team": None,
    "role": None,
    "member_status": None,
    "finder": False,
    "csrf": None,
    "waiting": None,
}


def test_viewer_is_empty_when_signed_out(environment):  # type: ignore[no-untyped-def]
    for cookie in ("", f"{COOKIE_NAME}=unknown", f"{COOKIE_NAME}=", "manager_session=old"):
        response = asyncio.run(manage(owner_request(cookie=cookie), environment, None, now=NOW))
        assert (response.status, response.data) == (200, SIGNED_OUT)
        assert "set-cookie" not in response.headers
    assert response.headers["referrer-policy"] == "same-origin"


@pytest.mark.parametrize(
    ("person", "expected"),
    [
        (
            {"status": "new", "team": None, "name": "sam"},
            {"name": "Sam", "email": "sam@example.com", "team": None, "member_status": "new"},
        ),
        (
            {"status": "pending", "team": "V"},
            {"name": "Them", "email": "them@example.com", "member_status": "pending"},
        ),
        ({"status": "approved"}, {"member_status": "approved", "role": "member"}),
        ({"status": "approved", "finder": True}, {"finder": True}),
        ({"status": "pending", "finder": True}, {"finder": False}),
    ],
)
def test_viewer_describes_the_signed_in_person(environment, person, expected):  # type: ignore[no-untyped-def]
    member_id, cookie = add_member(environment.sleeper_manager_state, **person)

    response = asyncio.run(manage(owner_request(cookie=cookie), environment, None, now=NOW))

    assert set(response.data) == set(SIGNED_OUT)
    team = "them" if person.get("team", "V") else None
    wanted = {"signed_in": True, "role": "member", "team": team, "csrf": proof(cookie), **expected}
    assert {name: response.data[name] for name in wanted} == wanted
    assert response.data["waiting"] is None
    text = json.dumps(response.data)
    assert f"sub-{member_id}" not in text and '"V"' not in text


def test_commissioner_sees_how_many_claims_wait(environment, owner):  # type: ignore[no-untyped-def]
    for team in ("V", "W"):
        add_member(environment.sleeper_manager_state, status="pending", team=team)

    data = asyncio.run(manage(owner_request(cookie=owner), environment, None, now=NOW)).data

    assert (data["role"], data["finder"], data["waiting"]) == ("commissioner", True, 2)


def test_logout_ends_the_session(environment):  # type: ignore[no-untyped-def]
    _, cookie = add_member(environment.sleeper_manager_state, status="new", team=None)

    def leave(csrf):  # type: ignore[no-untyped-def]
        req = owner_request("/manage/logout", method="POST", values={"csrf": csrf}, cookie=cookie)
        return asyncio.run(manage(req, environment, None, now=NOW))

    assert leave("wrong").status == 403
    response = leave(proof(cookie))

    assert (response.status, response.headers["location"]) == (303, "/")
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert "Path=/;" in response.headers["set-cookie"]
    assert leave(proof(cookie)).status == 401


@pytest.mark.parametrize("path", ["/manage/login", "/manage/save", "/manage/edit"])
def test_retired_paths_are_gone(environment, owner, path):  # type: ignore[no-untyped-def]
    req = owner_request(path, method="POST", values={"csrf": proof(owner)}, cookie=owner)

    assert asyncio.run(manage(req, environment, None, now=NOW)).status == 404


@pytest.mark.parametrize("path", ["/manage/override", "/manage/replan"])
def test_controls_belong_to_the_commissioner(environment, owner, store, path):  # type: ignore[no-untyped-def]
    before = _unverified(store)
    _, member = add_member(environment.sleeper_manager_state, finder=True)

    def call(cookie, csrf, origin="https://worker.test"):  # type: ignore[no-untyped-def]
        values = {**override_values(store), "request_id": CHANGE_ID, "csrf": csrf}
        req = owner_request(path, method="POST", values=values, cookie=cookie)
        req.headers["origin"] = origin
        return asyncio.run(manage(req, environment, None, now=NOW))

    signed_out, refused = call("", ""), call(member, proof(member))
    assert (signed_out.status, signed_out.data) == (401, {"status": "denied", "signed_in": False})
    assert (refused.status, refused.data) == (403, {"status": "denied", "signed_in": True})
    assert call(owner, proof(member)).status == 403
    for origin in (None, "null", "https://evil.test"):
        assert call(owner, proof(owner), origin).status == 403
    assert row(store) == before
    assert asyncio.run(store.list_scheduled_work()) == ()


def test_unreadable_accounts_are_reported_not_treated_as_signed_out(environment, owner):  # type: ignore[no-untyped-def]
    environment.sleeper_manager_state = None

    response = asyncio.run(manage(owner_request(cookie=owner), environment, None, now=NOW))

    assert (response.status, response.data["status"]) == (503, "message")


def test_public_home_hides_old_advice_while_correction_is_pending(store):  # type: ignore[no-untyped-def]
    from sleeper_manager.cloudflare.home import _recommendation
    from sleeper_manager.workflows.manager_decisions import ManagerAction

    asyncio.run(
        store.save_decision(
            row(store),
            ManagerAction.NOT_LOCKED,
            change_id=CHANGE_ID,
            now=NOW,
            actual_slot=(0, "PF"),
        )
    )
    result = asyncio.run(_recommendation(store, "league", 1, now=NOW))
    assert result[2] == "Updating your plan"
    assert "queued or running" in result[3]


def test_retry_plan_preserves_decisions_and_is_idempotent(environment, owner, store):  # type: ignore[no-untyped-def]
    req = owner_request(
        "/manage/replan",
        method="POST",
        cookie=owner,
        values={"csrf": proof(owner), "request_id": CHANGE_ID},
    )
    assert asyncio.run(manage(req, environment, None, now=NOW)).status == 303
    assert asyncio.run(manage(req, environment, None, now=NOW)).status == 303
    assert len(asyncio.run(store.list_scheduled_work())) == 1
    assert row(store).acknowledged_action == "locked"
    assert asyncio.run(store.decision_history("league", 1, 1)) == []


def _unverified(store, **changes):  # type: ignore[no-untyped-def]
    _with_owner_actions(store)
    fields = {
        "status": LockInOpportunityStatus.INELIGIBLE,
        "rostered_at_tipoff": False,
        "tipoff_unverified": True,
        "acknowledged_action": None,
        "acknowledged_at": None,
        **changes,
    }
    current = replace(row(store), **fields)
    asyncio.run(store.update_lock_in_opportunity(current, expected_version=current.row_version))
    return row(store)


def override_values(store):  # type: ignore[no-untyped-def]
    return {
        "player_id": "player",
        "game_id": "game",
        "version": str(row(store).row_version),
        "action": "lockable",
    }


def override_request(store, cookie, **overrides):  # type: ignore[no-untyped-def]
    values = {"csrf": proof(cookie), **override_values(store), **overrides}
    return owner_request("/manage/override", method="POST", values=values, cookie=cookie)


def test_override_marks_unverified_game_lockable_and_wakes_planning(environment, owner, store):  # type: ignore[no-untyped-def]
    _unverified(store)
    sent: list[str] = []

    class Queue:
        async def send(self, body: str, contentType: str) -> None:  # noqa: N803
            sent.append(body)

    environment.PLANNING_QUEUE = Queue()

    response = asyncio.run(manage(override_request(store, owner), environment, None, now=NOW))

    assert response.status == 303
    assert response.headers["location"] == "/"
    updated = row(store)
    assert updated.rostered_at_tipoff is True
    assert updated.tipoff_unverified is False
    assert len(sent) == 1


def test_override_marks_unverified_game_not_lockable(environment, owner, store):  # type: ignore[no-untyped-def]
    _unverified(store, status=LockInOpportunityStatus.ACTIONABLE, rostered_at_tipoff=True)

    req = override_request(store, owner, action="not_lockable")
    response = asyncio.run(manage(req, environment, None, now=NOW))

    assert response.status == 303
    assert row(store).status is LockInOpportunityStatus.INELIGIBLE
    assert row(store).tipoff_unverified is False


def test_override_refuses_sleeper_locked_row(environment, owner, store):  # type: ignore[no-untyped-def]
    before = _unverified(
        store,
        status=LockInOpportunityStatus.ACKNOWLEDGED_LOCKED,
        trace_json=json.dumps({"lock_source": "sleeper"}),
    )

    response = asyncio.run(manage(override_request(store, owner), environment, None, now=NOW))

    assert response.status == 400
    assert row(store) == before


@pytest.mark.parametrize(
    ("overrides", "status"),
    [
        ({"action": "locked"}, 400),
        ({"version": "x"}, 400),
        ({"version": "99"}, 409),
        ({"game_id": "missing"}, 404),
    ],
)
def test_invalid_overrides_change_nothing(environment, owner, store, overrides, status):  # type: ignore[no-untyped-def]
    before = _unverified(store)

    response = asyncio.run(
        manage(override_request(store, owner, **overrides), environment, None, now=NOW)
    )

    assert response.status == status
    assert row(store) == before


def test_override_refuses_a_verified_game(environment, owner, store):  # type: ignore[no-untyped-def]
    before = _unverified(store, tipoff_unverified=False)

    response = asyncio.run(manage(override_request(store, owner), environment, None, now=NOW))

    assert response.status == 400
    assert row(store) == before
