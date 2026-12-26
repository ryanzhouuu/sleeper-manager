"""Send people to Google and start their session when they come back."""

from dataclasses import replace
from datetime import datetime
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Any
from urllib.parse import parse_qs, urlparse

from sleeper_manager.cloudflare.access import read_cookie, session_cookie
from sleeper_manager.cloudflare.form_pages import FormPage, page
from sleeper_manager.cloudflare.google_sign_in import (
    GoogleClient,
    SignInError,
    exchange_code,
    sign_in_url,
)
from sleeper_manager.persistence.members import D1Members, GoogleProfile

RETURN_PAGES = ("/", "/trade", "/dashboard", "/members", "/analytics")
_ATTEMPT_COOKIE = "legends_signin"
_ATTEMPT_SECONDS = 600
_SETTINGS = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "APP_ORIGIN", "COMMISSIONER_EMAIL")


async def sign_in(request: Any, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """Answer `/auth/start` and `/auth/callback`. Every problem returns home with a reason."""
    url = urlparse(str(request.url))
    if url.path not in ("/auth/start", "/auth/callback"):
        return page("Not found", "", status=404)
    if request.method != "GET":
        return page("Method not allowed", "", status=405)
    client_id, client_secret, origin, commissioner_email = (
        str(getattr(env, name, None) or "").strip() for name in _SETTINGS
    )
    if not (client_id and client_secret and origin and commissioner_email):
        return _problem("not-set-up")
    client = GoogleClient(client_id, client_secret, origin.rstrip("/"))
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    if url.path == "/auth/start":
        return _start(client, query.get("next", ""))
    try:
        profile, return_page = await _finish(request, client, query, fetcher, now)
    except SignInError as error:
        return _problem(error.reason)
    try:
        members = D1Members(env.sleeper_manager_state)
        member = await members.sign_in(
            profile,
            commissioner_email=commissioner_email,
            owner_user_id=str(env.SLEEPER_USER_ID),
            now=now,
        )
        token = await members.start_session(member.member_id, now)
    except Exception as error:
        print(f"Session was not started: {type(error).__name__}")
        return _problem("unavailable")
    return _redirect(return_page, session_cookie(token))


def _start(client: GoogleClient, wanted: str) -> FormPage:
    """The cookie ties the return trip to this browser and remembers a page by its number."""
    state, nonce = token_urlsafe(24), token_urlsafe(24)
    index = RETURN_PAGES.index(wanted) if wanted in RETURN_PAGES else 0
    return _redirect(
        sign_in_url(client, state=state, nonce=nonce),
        f"{_ATTEMPT_COOKIE}={state}.{nonce}.{index}; Path=/auth; HttpOnly; Secure; "
        f"SameSite=Lax; Max-Age={_ATTEMPT_SECONDS}",
    )


async def _finish(
    request: Any, client: GoogleClient, query: dict[str, str], fetcher: Any, now: datetime
) -> tuple[GoogleProfile, str]:
    state, _, rest = read_cookie(request, _ATTEMPT_COOKIE).partition(".")
    nonce, _, index = rest.partition(".")
    pages = {str(number): path for number, path in enumerate(RETURN_PAGES)}
    if not (state and nonce and index in pages) or not compare_digest(
        state.encode(), query.get("state", "").encode()
    ):
        raise SignInError("expired")
    if "error" in query:
        raise SignInError("cancelled" if query["error"] == "access_denied" else "unavailable")
    if not query.get("code"):
        raise SignInError("expired")
    profile = await exchange_code(fetcher, client, code=query["code"], nonce=nonce, now=now)
    return profile, pages[index]


def _problem(reason: str) -> FormPage:
    return _redirect(f"/?sign-in={reason}")


def _redirect(location: str, cookie: str | None = None) -> FormPage:
    result = page("Continue", "", status=302)
    headers = {**result.headers, "location": location}
    if cookie is not None:
        headers["set-cookie"] = cookie
    return replace(result, headers=headers)


__all__ = ("RETURN_PAGES", "sign_in")
