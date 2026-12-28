import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from sleeper_manager.cloudflare.providers import (
    CloudflareESPNProvider,
    CloudflareProviderError,
    CloudflareSleeperClient,
    ProviderHTTPError,
    ProviderPayloadError,
)
from sleeper_manager.integrations.nba.espn import ESPNSchemaError
from tests.paths import FIXTURES_DIR

FIXTURES = FIXTURES_DIR
NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)


class Response:
    def __init__(self, status: int, payload: Any = None, *, invalid_json: bool = False) -> None:
        self.status = status
        self._payload = payload
        self._invalid_json = invalid_json

    async def json(self) -> Any:
        if self._invalid_json:
            raise ValueError("invalid json")
        return self._payload


class SequenceFetch:
    def __init__(self, *responses: object) -> None:
        self.responses = list(responses)
        self.urls: list[str] = []

    async def __call__(self, url: str) -> Response:
        self.urls.append(url)
        value = self.responses.pop(0)
        if isinstance(value, BaseException):
            raise value
        assert isinstance(value, Response)
        return value


class RecordingFetch(SequenceFetch):
    def __init__(self, *responses: object) -> None:
        super().__init__(*responses)
        self.requests: list[dict[str, Any]] = []

    async def __call__(self, url: str, **kwargs: Any) -> Response:
        self.requests.append({"url": url, **kwargs})
        return await super().__call__(url)


def _fixture(path: str) -> Any:
    return json.loads((FIXTURES / path).read_text())


def test_sleeper_player_game_stats_reads_the_stats_host() -> None:
    fetch = SequenceFetch(Response(200, {"3": []}))

    payload = asyncio.run(CloudflareSleeperClient(fetch).player_game_stats("1511", 2026))

    assert payload == {"3": []}
    assert fetch.urls == [
        "https://api.sleeper.com/stats/nba/player/1511?season_type=regular&season=2026&grouping=week"
    ]


def test_weekly_game_stats_reads_every_game() -> None:
    fetch = SequenceFetch(Response(200, [{"player_id": "1511"}]), Response(200, {"rows": []}))
    client = CloudflareSleeperClient(fetch)

    assert asyncio.run(client.weekly_game_stats(2026, 8)) == [{"player_id": "1511"}]
    assert fetch.urls == ["https://api.sleeper.com/stats/nba/2026/8?season_type=regular"]
    with pytest.raises(ProviderPayloadError):
        asyncio.run(client.weekly_game_stats(2026, 8))


def test_season_forecast_reads_the_projection_feed() -> None:
    fetch = SequenceFetch(Response(200, [{"player_id": "1511"}]))

    rows = asyncio.run(CloudflareSleeperClient(fetch).season_forecast(2026))

    assert rows == [{"player_id": "1511"}]
    assert fetch.urls == ["https://api.sleeper.com/projections/nba/2026?season_type=regular"]


def test_sleeper_matchup_legs_posts_unauthenticated_graphql() -> None:
    fetch = RecordingFetch(Response(200, {"data": {"matchup_legs_raw": []}}))

    assert asyncio.run(CloudflareSleeperClient(fetch).matchup_legs("L", 3)) == []

    (request,) = fetch.requests
    assert request["url"] == "https://sleeper.com/graphql"
    assert request["method"] == "POST"
    assert "authorization" not in {key.lower() for key in request["headers"]}
    query = json.loads(request["body"])["query"]
    assert 'matchup_legs_raw(league_id: "L", round: 3)' in query
    assert "starters_games" in query
    assert "mutation" not in query


@pytest.mark.parametrize(
    "payload",
    (
        {"data": {"matchup_legs_raw": None}, "errors": [{"message": "x"}]},
        {"data": {"matchup_legs_raw": []}, "errors": [{"message": "x"}]},
        {"data": {"matchup_legs_raw": None}},
        {"data": None},
        [],
    ),
)
def test_sleeper_matchup_legs_graphql_errors_raise_payload_error(payload: Any) -> None:
    fetch = RecordingFetch(Response(200, payload))

    with pytest.raises(ProviderPayloadError):
        asyncio.run(CloudflareSleeperClient(fetch).matchup_legs("L", 3))


def test_sleeper_league_players_posts_unauthenticated_graphql() -> None:
    fetch = RecordingFetch(Response(200, {"data": {"league_players": []}}))

    assert asyncio.run(CloudflareSleeperClient(fetch).league_players("L")) == []

    (request,) = fetch.requests
    assert (request["url"], request["method"]) == ("https://sleeper.com/graphql", "POST")
    assert "authorization" not in {key.lower() for key in request["headers"]}
    query = json.loads(request["body"])["query"]
    assert 'league_players(league_id: "L") { player_id settings }' in query
    assert "mutation" not in query


@pytest.mark.parametrize(
    "payload",
    (
        {"data": {"league_players": []}, "errors": [{"message": "x"}]},
        {"data": {"league_players": None}},
        {"data": {"matchup_legs_raw": []}},
        {"data": None},
        [],
    ),
)
def test_sleeper_league_players_graphql_errors_raise_payload_error(payload: Any) -> None:
    fetch = RecordingFetch(Response(200, payload))

    with pytest.raises(ProviderPayloadError):
        asyncio.run(CloudflareSleeperClient(fetch).league_players("L"))


def test_sleeper_matchup_legs_retries_transient_http_once() -> None:
    fetch = RecordingFetch(Response(503, {}), Response(200, {"data": {"matchup_legs_raw": []}}))

    assert asyncio.run(CloudflareSleeperClient(fetch).matchup_legs("L", 3)) == []
    assert len(fetch.requests) == 2
    assert all(request["method"] == "POST" for request in fetch.requests)


@pytest.mark.parametrize("status", (429, 500, 503))
def test_sleeper_fetch_retries_transient_http_once_and_validates_shape(status: int) -> None:
    fetch = SequenceFetch(
        Response(status, {}),
        Response(200, _fixture("sleeper/users.json")),
    )
    client = CloudflareSleeperClient(fetch, base_url="https://sleeper.test")

    users = asyncio.run(client.users("league-current"))

    assert len(users) == 2
    assert len(fetch.urls) == 2


@pytest.mark.parametrize("status", (400, 404))
def test_sleeper_fetch_does_not_retry_ordinary_4xx(status: int) -> None:
    fetch = SequenceFetch(Response(status, {}), Response(200, []))
    client = CloudflareSleeperClient(fetch)

    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(client.rosters("league-current"))

    assert captured.value.status == status
    assert len(fetch.urls) == 1


def test_invalid_json_and_payload_shape_are_not_retried() -> None:
    invalid_json = SequenceFetch(Response(200, invalid_json=True), Response(200, []))
    client = CloudflareSleeperClient(invalid_json)
    with pytest.raises(ProviderPayloadError, match="invalid JSON"):
        asyncio.run(client.users("league-current"))
    assert len(invalid_json.urls) == 1

    invalid_shape = SequenceFetch(Response(200, {}), Response(200, []))
    client = CloudflareSleeperClient(invalid_shape)
    with pytest.raises(ProviderPayloadError, match="object list"):
        asyncio.run(client.users("league-current"))
    assert len(invalid_shape.urls) == 1


def test_network_failure_retries_once_then_fails() -> None:
    fetch = SequenceFetch(OSError("network down"), OSError("still down"))
    client = CloudflareSleeperClient(fetch, timeout=timedelta(milliseconds=10))

    with pytest.raises(CloudflareProviderError, match="request failed"):
        asyncio.run(client.state())

    assert len(fetch.urls) == 2


def test_timeout_retries_once_then_fails() -> None:
    class SlowFetch:
        def __init__(self) -> None:
            self.calls = 0

        async def __call__(self, url: str) -> Response:
            del url
            self.calls += 1
            await asyncio.sleep(0.05)
            return Response(200, {})

    fetch = SlowFetch()
    client = CloudflareSleeperClient(fetch, timeout=timedelta(milliseconds=1))

    with pytest.raises(CloudflareProviderError, match="request failed"):
        asyncio.run(client.state())

    assert fetch.calls == 2


def test_espn_adapter_uses_recorded_fixture_and_does_not_retry_schema_drift() -> None:
    roster_fetch = SequenceFetch(Response(200, _fixture("espn/roster.json")))
    provider = CloudflareESPNProvider(roster_fetch, clock=lambda: NOW)
    roster = asyncio.run(provider.team_roster("12"))
    assert roster.records
    assert roster.quality.retrieved_at == NOW

    drifted = SequenceFetch(Response(200, {"athletes": [{"id": "1"}]}), Response(200, {}))
    provider = CloudflareESPNProvider(drifted, clock=lambda: NOW)
    with pytest.raises(ESPNSchemaError):
        asyncio.run(provider.team_roster("12"))
    assert len(drifted.urls) == 1


def test_espn_legitimate_empty_schedule_is_preserved() -> None:
    fetch = SequenceFetch(Response(200, {"events": []}))
    provider = CloudflareESPNProvider(fetch, clock=lambda: NOW)

    result = asyncio.run(provider.team_schedule("12", 2026))

    assert result.records == ()
    assert result.quality.record_count == 0


def test_espn_team_routes_translate_rejected_abbreviations() -> None:
    """Forecast lookup reaches ESPN roster and schedule routes for both aliases."""

    roster_fetch = SequenceFetch(Response(200, _fixture("espn/roster.json")))
    provider = CloudflareESPNProvider(roster_fetch, clock=lambda: NOW)
    asyncio.run(provider.team_roster("NOP"))
    assert roster_fetch.urls == [
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/no/roster"
    ]

    schedule_fetch = SequenceFetch(Response(200, {"events": []}))
    provider = CloudflareESPNProvider(schedule_fetch, clock=lambda: NOW)
    asyncio.run(provider.team_schedule("UTA", 2026))
    assert schedule_fetch.urls == [
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/utah/schedule?season=2026&seasontype=2"
    ]


@pytest.mark.parametrize("failure", (403, 429, 503, OSError("network down")))
def test_espn_switches_hosts_within_the_two_attempt_budget(failure: int | Exception) -> None:
    """An alternate host can recover a denied or unavailable public endpoint."""
    fetch = SequenceFetch(
        Response(failure) if isinstance(failure, int) else failure,
        Response(200, {"events": []}),
    )
    result = asyncio.run(CloudflareESPNProvider(fetch).team_schedule("DEN", 2027))
    assert result.records == ()
    assert fetch.urls == [
        f"https://{host}/apis/site/v2/sports/basketball/nba/teams/DEN/schedule?season=2027&seasontype=2"
        for host in ("site.api.espn.com", "site.web.api.espn.com")
    ]


def test_espn_both_hosts_unavailable_is_an_explicit_error() -> None:
    fetch = SequenceFetch(Response(403), Response(503), Response(200, {"events": []}))
    with pytest.raises(ProviderHTTPError) as captured:
        asyncio.run(CloudflareESPNProvider(fetch).team_schedule("DEN", 2027))
    assert captured.value.status == 503
    assert "site.web.api.espn.com" in captured.value.resource
    assert len(fetch.urls) == 2


def test_espn_timeout_uses_the_alternate_without_extra_retries() -> None:
    urls: list[str] = []

    async def fetch(url: str) -> Response:
        urls.append(url)
        if len(urls) == 1:
            await asyncio.sleep(0.05)
        return Response(200, {"events": []})

    provider = CloudflareESPNProvider(fetch, timeout=timedelta(milliseconds=1))
    assert asyncio.run(provider.team_schedule("DEN", 2027)).records == ()
    assert len(urls) == 2
    assert "site.web.api.espn.com" in urls[1]


@pytest.mark.parametrize("failure", (Response(404), Response(200, invalid_json=True)))
def test_espn_does_not_hide_missing_resources_or_invalid_json(failure: Response) -> None:
    fetch = SequenceFetch(failure, Response(200, {"events": []}))
    with pytest.raises(CloudflareProviderError):
        asyncio.run(CloudflareESPNProvider(fetch).team_schedule("DEN", 2027))
    assert len(fetch.urls) == 1


def test_custom_espn_base_does_not_fall_back_to_public_hosts() -> None:
    fetch = SequenceFetch(Response(403), Response(200, {"events": []}))
    with pytest.raises(ProviderHTTPError):
        asyncio.run(
            CloudflareESPNProvider(fetch, base_url="https://espn.test").team_schedule("DEN", 2027)
        )
    assert fetch.urls == ["https://espn.test/teams/DEN/schedule?season=2027&seasontype=2"]
