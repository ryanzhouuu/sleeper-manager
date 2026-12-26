"""Who is asking: the session cookie, its member, and the refusals routes share."""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from typing import Any

from sleeper_manager.cloudflare.form_pages import (
    FormPage,
    form_values,
    message_page,
    page,
    same_origin,
)
from sleeper_manager.persistence.members import SESSION_LENGTH, D1Members, Member

COOKIE_NAME = "legends_session"


@dataclass(frozen=True, slots=True)
class Viewer:
    """`member` is None without a live session."""

    member: Member | None
    token: str

    @property
    def approved(self) -> bool:
        return self.member is not None and self.member.approved

    @property
    def commissioner(self) -> bool:
        return self.member is not None and self.member.commissioner

    @property
    def can_search(self) -> bool:
        return self.member is not None and self.member.can_search


async def load_viewer(request: Any, env: Any, now: datetime) -> Viewer:
    """Read the member on every request, so lost permissions apply to the next one."""
    token = read_cookie(request, COOKIE_NAME)
    if not token:
        return Viewer(None, "")
    member = await D1Members(env.sleeper_manager_state).viewer(token, now)
    return Viewer(member, token if member is not None else "")


def read_cookie(request: Any, name: str) -> str:
    header = str(request.headers.get("cookie") or "")
    if len(header) > 4096:
        return ""
    cookies: SimpleCookie = SimpleCookie()
    try:
        cookies.load(header)
    except CookieError:
        return ""
    return cookies[name].value if name in cookies else ""


def csrf_proof(token: str) -> str:
    return hmac.new(token.encode(), b"csrf", hashlib.sha256).hexdigest()


def valid_csrf(provided: str, viewer: Viewer) -> bool:
    return viewer.member is not None and hmac.compare_digest(
        provided.encode(), csrf_proof(viewer.token).encode()
    )


async def proven_form(request: Any, viewer: Viewer) -> dict[str, str] | FormPage:
    """Read a form sent by this app within the viewer's session, or explain the refusal."""
    if not same_origin(request):
        return message_page("Request rejected", 403, "Open the page again.")
    try:
        values = await form_values(request)
    except (ValueError, UnicodeError):
        return message_page("Invalid form", 400, "Reload the page and try again.")
    if not valid_csrf(values.get("csrf", ""), viewer):
        return message_page("Session changed", 403, "Reload the page and retry.")
    return values


def session_cookie(token: str, *, expired: bool = False) -> str:
    """Lax, because a Strict cookie is not sent on the way back from Google."""
    age = 0 if expired else int(SESSION_LENGTH.total_seconds())
    return f"{COOKIE_NAME}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={age}"


def denied(viewer: Viewer) -> FormPage:
    signed_in = viewer.member is not None
    return page(
        "Access denied",
        "",
        status=403 if signed_in else 401,
        data={"status": "denied", "signed_in": signed_in},
    )


__all__ = (
    "COOKIE_NAME",
    "Viewer",
    "csrf_proof",
    "denied",
    "load_viewer",
    "proven_form",
    "read_cookie",
    "session_cookie",
    "valid_csrf",
)
