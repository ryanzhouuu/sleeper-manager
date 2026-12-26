"""Only the commissioner can read the dashboard."""

import asyncio
from datetime import UTC, datetime

import pytest

from sleeper_manager.cloudflare.routes import RouteResponse
from sleeper_manager.cloudflare.worker import Default
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_manager_store import NOW


class _Env:
    SLEEPER_LEAGUE_ID = "league-1"
    SLEEPER_USER_ID = "user-1"
    TIMEZONE = "America/Chicago"

    def __init__(self) -> None:
        self.sleeper_manager_state = member_database()

    def commissioner(self) -> str:
        return add_member(self.sleeper_manager_state, role="commissioner", team="U")[1]


class _Request:
    def __init__(self, method: str, url: str, cookie: str = "") -> None:
        self.method = method
        self.url = url
        self.headers = {"cookie": cookie}


class _Clock(datetime):
    """Sessions in these tests start at a fixed time, while the Worker reads the clock."""

    @classmethod
    def now(cls, tz=None):  # type: ignore[no-untyped-def]
        return NOW


@pytest.fixture(autouse=True)
def clock(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr("sleeper_manager.cloudflare.worker.datetime", _Clock)


def test_get_home_uses_worker_configuration(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seen: dict[str, object] = {}

    async def fake_build_home(**kwargs: object) -> RouteResponse:
        seen.update(kwargs)
        return RouteResponse(
            200,
            {"league": {"name": "Lock In", "week": 3, "timezone": "America/Chicago"}},
        )

    async def fake_initialize(self) -> None:  # type: ignore[no-untyped-def]
        return None

    monkeypatch.setattr("sleeper_manager.cloudflare.worker.build_home", fake_build_home)
    monkeypatch.setattr(
        "sleeper_manager.cloudflare.worker.D1ManagerStore.initialize",
        fake_initialize,
    )
    entrypoint = Default()
    entrypoint.env = _Env()
    cookie = entrypoint.env.commissioner()

    response = asyncio.run(entrypoint.fetch(_Request("GET", "https://worker.test/home", cookie)))

    assert response.status_code == 200
    assert seen["league_id"] == "league-1"
    assert seen["user_id"] == "user-1"
    assert seen["timezone_name"] == "America/Chicago"
    assert isinstance(seen["now"], datetime)
    assert seen["now"].tzinfo is UTC


def test_post_home_is_method_not_allowed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fail_build_home(**kwargs: object) -> RouteResponse:
        raise AssertionError(kwargs)

    monkeypatch.setattr("sleeper_manager.cloudflare.worker.build_home", fail_build_home)
    entrypoint = Default()
    entrypoint.env = _Env()

    response = asyncio.run(
        entrypoint.fetch(_Request("POST", "https://worker.test/home?token=secret"))
    )

    assert response.status_code == 405
    assert response.payload == {"status": "method_not_allowed"}


def test_missing_league_configuration_is_unavailable(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fail_build_home(**kwargs: object) -> RouteResponse:
        raise AssertionError(kwargs)

    monkeypatch.setattr("sleeper_manager.cloudflare.worker.build_home", fail_build_home)
    entrypoint = Default()
    entrypoint.env = _Env()
    entrypoint.env.SLEEPER_LEAGUE_ID = ""
    cookie = entrypoint.env.commissioner()

    response = asyncio.run(entrypoint.fetch(_Request("GET", "https://worker.test/home", cookie)))

    assert response.status_code == 503
    assert response.payload == {"status": "league_unavailable"}


def test_home_is_refused_to_everyone_else(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fail_build_home(**kwargs: object) -> RouteResponse:
        raise AssertionError(kwargs)

    monkeypatch.setattr("sleeper_manager.cloudflare.worker.build_home", fail_build_home)
    entrypoint = Default()
    entrypoint.env = _Env()
    _, member = add_member(entrypoint.env.sleeper_manager_state, finder=True)

    for cookie, status, signed_in in (("", 401, False), (member, 403, True)):
        request = _Request("GET", "https://worker.test/home", cookie)
        response = asyncio.run(entrypoint.fetch(request))
        assert response.status_code == status
        assert response.payload == {"status": "denied", "signed_in": signed_in}


def test_unreadable_accounts_make_home_unavailable() -> None:
    entrypoint = Default()
    entrypoint.env = _Env()
    cookie = entrypoint.env.commissioner()
    entrypoint.env.sleeper_manager_state = None  # type: ignore[assignment]

    response = asyncio.run(entrypoint.fetch(_Request("GET", "https://worker.test/home", cookie)))

    assert (response.status_code, response.payload) == (503, {"status": "league_unavailable"})


def test_unknown_path_stays_not_found() -> None:
    entrypoint = Default()
    entrypoint.env = _Env()
    response = asyncio.run(entrypoint.fetch(_Request("GET", "https://worker.test/missing")))
    assert response.status_code == 404
