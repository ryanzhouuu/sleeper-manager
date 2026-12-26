"""Trade a Google sign-in code for a verified profile.

Codes, tokens and emails are never logged.
"""

import asyncio
import base64
import inspect
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from hmac import compare_digest
from typing import Any
from urllib.parse import urlencode

from sleeper_manager.persistence.members import GoogleProfile

_SIGN_IN_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
_TIMEOUT_SECONDS = 15


class SignInError(Exception):
    """`reason` is "expired", "unavailable", "unverified" or "cancelled"."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class GoogleClient:
    client_id: str
    client_secret: str
    app_origin: str

    @property
    def redirect_uri(self) -> str:
        return f"{self.app_origin}/auth/callback"


def sign_in_url(client: GoogleClient, *, state: str, nonce: str) -> str:
    """Always show the account chooser, so someone who used the wrong account can switch."""
    query = {
        "client_id": client.client_id,
        "redirect_uri": client.redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account",
    }
    return f"{_SIGN_IN_URL}?{urlencode(query)}"


async def exchange_code(
    fetcher: Any, client: GoogleClient, *, code: str, nonce: str, now: datetime
) -> GoogleProfile:
    """Send the code once: Google accepts each one a single time, so a retry cannot help."""
    try:
        status, payload = await asyncio.wait_for(
            _request_token(fetcher, client, code), timeout=_TIMEOUT_SECONDS
        )
    except Exception as error:
        print(f"Google sign-in failed: {type(error).__name__}")
        raise SignInError("unavailable") from None
    if status == 400:
        raise SignInError("expired")
    if not 200 <= status < 300:
        print(f"Google sign-in failed: HTTP {status}")
        raise SignInError("unavailable")
    token = payload.get("id_token") if isinstance(payload, Mapping) else None
    return _profile(_claims(token), client, nonce, now)


async def _request_token(fetcher: Any, client: GoogleClient, code: str) -> tuple[int, Any]:
    response = await fetcher(
        _TOKEN_URL,
        method="POST",
        headers={"content-type": "application/x-www-form-urlencoded"},
        body=urlencode(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client.client_id,
                "client_secret": client.client_secret,
                "redirect_uri": client.redirect_uri,
            }
        ),
    )
    status = int(response.status)
    if not 200 <= status < 300:
        return status, None
    payload = response.json()
    return status, await payload if inspect.isawaitable(payload) else payload


def _claims(token: object) -> Mapping[str, Any]:
    """Google's signature is not checked: the token came straight from Google over HTTPS."""
    try:
        if not isinstance(token, str):
            raise ValueError("No token")
        _, body, _ = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except ValueError:
        raise SignInError("expired") from None
    if not isinstance(claims, Mapping):
        raise SignInError("expired")
    return claims


def _profile(
    claims: Mapping[str, Any], client: GoogleClient, nonce: str, now: datetime
) -> GoogleProfile:
    sub, email, name = (_text(claims, field) for field in ("sub", "email", "name"))
    expires = claims.get("exp")
    trusted = (
        _text(claims, "iss") in _ISSUERS
        and claims.get("aud") == client.client_id
        and isinstance(expires, int | float)
        and expires > now.timestamp()
        and compare_digest(_text(claims, "nonce").encode(), nonce.encode())
    )
    if not (trusted and nonce and sub and email):
        raise SignInError("expired")
    if claims.get("email_verified") not in (True, "true"):
        raise SignInError("unverified")
    return GoogleProfile(sub, email, name or email.split("@")[0])


def _text(claims: Mapping[str, Any], field: str) -> str:
    value = claims.get(field)
    return value.strip() if isinstance(value, str) else ""


__all__ = ("GoogleClient", "SignInError", "exchange_code", "sign_in_url")
