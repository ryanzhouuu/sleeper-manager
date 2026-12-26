"""A Google code becomes a profile only through one exchange and a checked token."""

import asyncio
import base64
import json
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from sleeper_manager.cloudflare.google_sign_in import (
    GoogleClient,
    SignInError,
    exchange_code,
    sign_in_url,
)
from sleeper_manager.persistence.members import GoogleProfile

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
CLIENT = GoogleClient("client-id", "client-secret", "https://app.test")
CLAIMS: dict[str, object] = {
    "iss": "https://accounts.google.com",
    "aud": "client-id",
    "exp": int(NOW.timestamp()) + 3600,
    "nonce": "n-1",
    "sub": "g-1",
    "email": "sam@example.com",
    "email_verified": True,
    "name": "Sam",
}


def id_token(**changes: object) -> str:
    claims = {name: value for name, value in {**CLAIMS, **changes}.items() if value is not None}
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"header.{body}.signature"


class FakeResponse:
    def __init__(self, status: int, payload: object) -> None:
        self.status = status
        self._payload = payload

    async def json(self) -> object:
        return self._payload


class FakeGoogle:
    def __init__(self, token: object = None, *, status: int = 200, broken: bool = False) -> None:
        self.payload = {"id_token": token if token is not None else id_token()}
        self.status = status
        self.broken = broken
        self.calls: list[tuple[str, dict[str, object]]] = []

    async def __call__(self, url: str, **options: object) -> FakeResponse:
        self.calls.append((url, options))
        if self.broken:
            raise RuntimeError("connection lost")
        return FakeResponse(self.status, self.payload)


def _exchange(google: FakeGoogle) -> GoogleProfile:
    return asyncio.run(exchange_code(google, CLIENT, code="code-1", nonce="n-1", now=NOW))


def _reason(google: FakeGoogle) -> str:
    with pytest.raises(SignInError) as caught:
        _exchange(google)
    return caught.value.reason


def test_sign_in_url_asks_only_for_identity() -> None:
    url = urlparse(sign_in_url(CLIENT, state="s-1", nonce="n-1"))

    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "accounts.google.com",
        "/o/oauth2/v2/auth",
    )
    assert {name: value for name, (value,) in parse_qs(url.query).items()} == {
        "client_id": "client-id",
        "redirect_uri": "https://app.test/auth/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": "s-1",
        "nonce": "n-1",
        "prompt": "select_account",
    }


def test_code_is_sent_once_with_the_secret() -> None:
    google = FakeGoogle()

    assert _exchange(google) == GoogleProfile("g-1", "sam@example.com", "Sam")

    ((url, options),) = google.calls
    assert (url, options["method"]) == ("https://oauth2.googleapis.com/token", "POST")
    assert options["headers"] == {"content-type": "application/x-www-form-urlencoded"}
    assert {name: value for name, (value,) in parse_qs(str(options["body"])).items()} == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "redirect_uri": "https://app.test/auth/callback",
    }


@pytest.mark.parametrize("google", [FakeGoogle(broken=True), FakeGoogle(status=500)])
def test_failed_exchange_is_never_repeated(google: FakeGoogle) -> None:
    assert _reason(google) == "unavailable"
    assert len(google.calls) == 1


def test_rejected_code_reads_as_expired() -> None:
    assert _reason(FakeGoogle(status=400)) == "expired"


@pytest.mark.parametrize(
    "token",
    [
        id_token(iss="https://evil.test"),
        id_token(iss=None),
        id_token(iss=["accounts.google.com"]),
        id_token(aud="another-client"),
        id_token(aud=["client-id"]),
        id_token(exp=int(NOW.timestamp())),
        id_token(exp=None),
        id_token(exp="soon"),
        id_token(nonce="n-2"),
        id_token(nonce=None),
        id_token(sub=None),
        id_token(sub=""),
        id_token(email=None),
        "not-a-token",
        "a.%%%.c",
        "a.W10.c",
        7,
    ],
)
def test_untrusted_tokens_are_refused(token: object) -> None:
    assert _reason(FakeGoogle(token)) == "expired"


def test_response_without_a_token_is_refused() -> None:
    google = FakeGoogle()
    google.payload = {}

    assert _reason(google) == "expired"


@pytest.mark.parametrize("issuer", ["accounts.google.com", "https://accounts.google.com"])
def test_both_google_issuers_are_accepted(issuer: str) -> None:
    assert _exchange(FakeGoogle(id_token(iss=issuer))).sub == "g-1"


@pytest.mark.parametrize("verified", [False, "false", None])
def test_unverified_email_is_refused(verified: object) -> None:
    assert _reason(FakeGoogle(id_token(email_verified=verified))) == "unverified"


def test_verified_flag_may_be_text() -> None:
    assert _exchange(FakeGoogle(id_token(email_verified="true"))).email == "sam@example.com"


@pytest.mark.parametrize("name", [None, "", "  "])
def test_missing_name_uses_the_email(name: str | None) -> None:
    assert _exchange(FakeGoogle(id_token(name=name))).name == "sam"
