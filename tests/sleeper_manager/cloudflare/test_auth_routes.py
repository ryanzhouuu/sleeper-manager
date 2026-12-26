"""Sign-in goes to Google and back, and only to pages of this site."""

import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from sleeper_manager.cloudflare.access import load_viewer
from sleeper_manager.cloudflare.auth_routes import sign_in
from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.cloudflare.worker import Default
from tests.sleeper_manager.cloudflare.form_request_support import request
from tests.sleeper_manager.cloudflare.test_google_sign_in import FakeGoogle, id_token
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_manager_store import NOW

SETTINGS = {
    "GOOGLE_CLIENT_ID": "client-id",
    "GOOGLE_CLIENT_SECRET": "client-secret",
    "COMMISSIONER_EMAIL": "owner@example.com",
    "APP_ORIGIN": "https://app.test",
}
LIVE = int(NOW.timestamp()) + 3600


@pytest.fixture
def env() -> SimpleNamespace:
    return SimpleNamespace(**SETTINGS, SLEEPER_USER_ID="U", sleeper_manager_state=member_database())


def _visit(
    env: SimpleNamespace,
    path: str,
    google: FakeGoogle | None = None,
    *,
    cookie: str = "",
    method: str = "GET",
) -> FormPage:
    call = request(method)
    call.url = "https://worker.test" + path
    call.headers["cookie"] = cookie
    return asyncio.run(sign_in(call, env, google or FakeGoogle(), now=NOW))


def _attempt(env: SimpleNamespace, page: str = "/trade") -> tuple[str, str, str]:
    """Start signing in; returns the cookie, state and nonce."""
    reply = _visit(env, f"/auth/start?next={page}")
    sent = parse_qs(urlparse(reply.headers["location"]).query)
    return reply.headers["set-cookie"].split(";")[0], sent["state"][0], sent["nonce"][0]


def _finish(
    env: SimpleNamespace, page: str = "/trade", **claims: object
) -> tuple[FormPage, FakeGoogle]:
    cookie, state, nonce = _attempt(env, page)
    google = FakeGoogle(id_token(**{"nonce": nonce, "exp": LIVE, **claims}))
    return _visit(env, f"/auth/callback?code=c&state={state}", google, cookie=cookie), google


def test_start_redirects_to_google_and_remembers_the_attempt(env: SimpleNamespace) -> None:
    reply = _visit(env, "/auth/start?next=/trade")

    assert reply.status == 302
    target = urlparse(reply.headers["location"])
    assert target.netloc == "accounts.google.com"
    assert parse_qs(target.query)["redirect_uri"] == ["https://app.test/auth/callback"]
    name, *flags = reply.headers["set-cookie"].split("; ")
    assert name.startswith("legends_signin=")
    assert set(flags) == {"HttpOnly", "Secure", "SameSite=Lax", "Path=/auth", "Max-Age=600"}
    assert _attempt(env) != _attempt(env)


def test_callback_signs_in_and_returns_to_the_page(env: SimpleNamespace) -> None:
    reply, google = _finish(env)

    assert (reply.status, reply.headers["location"]) == (302, "/trade")
    assert len(google.calls) == 1
    cookie, *flags = reply.headers["set-cookie"].split("; ")
    assert cookie.startswith("legends_session=")
    assert set(flags) == {"HttpOnly", "Secure", "SameSite=Lax", "Path=/", "Max-Age=2592000"}
    call = request()
    call.headers["cookie"] = f"theme=dark; {cookie}"
    viewer = asyncio.run(load_viewer(call, env, NOW))
    assert viewer.member is not None and viewer.member.email == "sam@example.com"
    assert not viewer.approved


def test_the_commissioner_is_recognized(env: SimpleNamespace) -> None:
    reply, _ = _finish(env, email="owner@example.com")

    call = request()
    call.headers["cookie"] = reply.headers["set-cookie"].split(";")[0]
    viewer = asyncio.run(load_viewer(call, env, NOW))
    assert viewer.commissioner and viewer.member is not None
    assert viewer.member.sleeper_user_id == "U"


@pytest.mark.parametrize("page", ["/", "/trade", "/dashboard", "/members", "/analytics"])
def test_every_page_can_be_returned_to(env: SimpleNamespace, page: str) -> None:
    assert _finish(env, page)[0].headers["location"] == page


@pytest.mark.parametrize("page", ["//evil.test", "https://evil.test", "/manage", ""])
def test_return_page_must_be_known(env: SimpleNamespace, page: str) -> None:
    assert _finish(env, page)[0].headers["location"] == "/"


@pytest.mark.parametrize(
    "cookie", ["", "legends_signin=", "legends_signin=other.n.1", "legends_signin=a.b", "tampered"]
)
def test_callback_needs_the_matching_attempt(env: SimpleNamespace, cookie: str) -> None:
    _, state, _ = _attempt(env)
    google = FakeGoogle()

    reply = _visit(env, f"/auth/callback?code=c&state={state}", google, cookie=cookie)

    assert (reply.status, reply.headers["location"]) == (302, "/?sign-in=expired")
    assert "set-cookie" not in reply.headers
    assert google.calls == []


@pytest.mark.parametrize("query", ["", "?code=c", "?state=", "?code=c&state="])
def test_callback_needs_a_state_and_code(env: SimpleNamespace, query: str) -> None:
    google = FakeGoogle()

    for cookie in (_attempt(env)[0], "legends_signin=..0"):
        reply = _visit(env, "/auth/callback" + query, google, cookie=cookie)
        assert reply.headers["location"] == "/?sign-in=expired"
    assert google.calls == []


@pytest.mark.parametrize("page", ["9", "-1", "x", "", "1.1", "²"])
def test_a_changed_return_page_is_refused(env: SimpleNamespace, page: str) -> None:
    cookie, state, _ = _attempt(env)
    changed = cookie.rpartition(".")[0] + "." + page

    reply = _visit(env, f"/auth/callback?code=c&state={state}", cookie=changed)

    assert reply.headers["location"] == "/?sign-in=expired"


@pytest.mark.parametrize(
    ("google", "extra", "reason"),
    [
        (FakeGoogle(), "&error=access_denied", "cancelled"),
        (FakeGoogle(), "&error=server_error", "unavailable"),
        (FakeGoogle(status=400), "&code=c", "expired"),
        (FakeGoogle(broken=True), "&code=c", "unavailable"),
    ],
)
def test_problems_return_home_with_a_reason(
    env: SimpleNamespace, google: FakeGoogle, extra: str, reason: str
) -> None:
    cookie, state, _ = _attempt(env)

    reply = _visit(env, f"/auth/callback?state={state}{extra}", google, cookie=cookie)

    assert (reply.status, reply.headers["location"]) == (302, f"/?sign-in={reason}")
    assert "set-cookie" not in reply.headers


def test_an_unverified_email_creates_nobody(env: SimpleNamespace) -> None:
    reply, _ = _finish(env, email_verified=False)

    assert reply.headers["location"] == "/?sign-in=unverified"
    rows = env.sleeper_manager_state.connection.execute("SELECT * FROM members").fetchall()
    assert rows == []


def test_storage_problems_are_not_a_crash(env: SimpleNamespace) -> None:
    env.sleeper_manager_state = None

    assert _finish(env)[0].headers["location"] == "/?sign-in=unavailable"


@pytest.mark.parametrize("name", SETTINGS)
@pytest.mark.parametrize("path", ["/auth/start", "/auth/callback?code=c&state=s"])
def test_missing_settings_say_so(env: SimpleNamespace, name: str, path: str) -> None:
    setattr(env, name, "")
    assert _visit(env, path).headers["location"] == "/?sign-in=not-set-up"

    delattr(env, name)
    assert _visit(env, path).headers["location"] == "/?sign-in=not-set-up"


@pytest.mark.parametrize("path", ["/auth/start", "/auth/callback"])
def test_only_get_is_allowed(env: SimpleNamespace, path: str) -> None:
    assert _visit(env, path, method="POST").status == 405


def test_the_worker_serves_sign_in_and_nothing_else_under_auth(env: SimpleNamespace) -> None:
    worker = Default()
    worker.env = env
    for path, status in (("/auth/start", 302), ("/auth/other", 404)):
        call = request()
        call.url = "https://worker.test" + path
        assert asyncio.run(worker.fetch(call)).status_code == status
