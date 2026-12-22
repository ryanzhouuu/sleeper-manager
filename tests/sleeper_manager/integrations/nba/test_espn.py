import asyncio
import json
from datetime import UTC, date, datetime

import httpx
import pytest

from sleeper_manager.domain.nba import AvailabilityStatus, GameStatus
from sleeper_manager.integrations.nba.espn import (
    ESPNClient,
    ESPNSchemaError,
    parse_game_summary,
    parse_injuries,
    parse_scoreboard,
    parse_team_roster,
    parse_team_schedule,
)
from tests.paths import FIXTURES_DIR

FIXTURES = FIXTURES_DIR / "espn"
RETRIEVED_AT = datetime(2026, 8, 4, 4, tzinfo=UTC)


def test_client_requests_regular_season_even_during_preseason() -> None:
    """An omitted phase returns the preseason slate in October."""
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"events": []})

    async def read() -> None:
        async with httpx.AsyncClient(
            base_url="https://espn.test", transport=httpx.MockTransport(respond)
        ) as client:
            result = await ESPNClient(client=client).team_schedule("DEN", 2027)
            assert result.records == ()

    asyncio.run(read())
    assert requests[0].url.path == "/teams/DEN/schedule"
    assert dict(requests[0].url.params) == {"season": "2027", "seasontype": "2"}


def fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_scoreboard_normalizes_statuses_and_utc_times() -> None:
    result = parse_scoreboard(fixture("scoreboard.json"), retrieved_at=RETRIEVED_AT)

    assert [game.status for game in result.records] == [
        GameStatus.SCHEDULED,
        GameStatus.IN_PROGRESS,
        GameStatus.FINAL,
    ]
    assert result.records[0].start_time.tzinfo is UTC
    assert result.quality.record_count == 3


def test_scoreboard_normalizes_postponed_and_canceled_games() -> None:
    result = parse_scoreboard(fixture("status_edges.json"), retrieved_at=RETRIEVED_AT)

    assert [game.status for game in result.records] == [
        GameStatus.POSTPONED,
        GameStatus.CANCELED,
    ]


def test_empty_scoreboard_is_a_valid_empty_result() -> None:
    result = parse_scoreboard({"events": []}, retrieved_at=RETRIEVED_AT)

    assert result.records == ()
    assert result.quality.state.value == "empty"


def test_summary_normalizes_box_score_and_did_not_play() -> None:
    result = parse_game_summary(fixture("summary.json"), retrieved_at=RETRIEVED_AT)

    first, second = result.records.player_box_scores
    assert first.line.points == 28
    assert first.line.three_pointers_made == 2
    assert first.minutes == pytest.approx(34.5)
    assert first.did_play
    assert not second.did_play
    assert second.minutes is None


def test_injuries_normalize_availability() -> None:
    result = parse_injuries(fixture("injuries.json"), retrieved_at=RETRIEVED_AT)

    assert [record.status for record in result.records] == [
        AvailabilityStatus.QUESTIONABLE,
        AvailabilityStatus.OUT,
    ]


@pytest.mark.parametrize(
    ("details", "expected"),
    (
        ({"returnDate": "2027-01-09"}, date(2027, 1, 9)),
        ({"returnDate": "soon"}, None),
        ({"returnDate": 20270109}, None),
        ({"type": "Ankle"}, None),
        (None, None),
    ),
)
def test_injury_keeps_expected_return(details: object, expected: date | None) -> None:
    result = parse_injuries(
        {"injuries": [{"athlete": {"id": "espn-1"}, "status": "Out", "details": details}]},
        retrieved_at=RETRIEVED_AT,
    )

    assert [record.expected_return for record in result.records] == [expected]


def test_roster_and_schedule_are_canonical() -> None:
    roster = parse_team_roster(
        fixture("roster.json"), team_id="team-home", retrieved_at=RETRIEVED_AT
    )
    schedule = parse_team_schedule(fixture("schedule.json"), retrieved_at=RETRIEVED_AT)

    assert roster.records[0].provider_id == "espn-1"
    assert roster.records[0].team_abbreviation == "DEN"
    assert schedule.records[0].status is GameStatus.FINAL


def test_schedule_keeps_competitor_abbreviations() -> None:
    schedule = parse_team_schedule(
        {
            "events": [
                {
                    "id": "game-1",
                    "date": "2026-10-21T23:00:00Z",
                    "competitions": [
                        {
                            "competitors": [
                                {
                                    "homeAway": "home",
                                    "team": {"id": "18", "abbreviation": "NY"},
                                },
                                {
                                    "homeAway": "away",
                                    "team": {"id": "2", "abbreviation": "BOS"},
                                },
                            ],
                            "status": {"type": {"name": "STATUS_SCHEDULED", "state": "pre"}},
                        }
                    ],
                }
            ]
        },
        retrieved_at=RETRIEVED_AT,
    )

    game = schedule.records[0]
    assert game.home_abbreviation == "NY"
    assert game.away_abbreviation == "BOS"


def test_malformed_scoreboard_is_an_explicit_schema_error() -> None:
    with pytest.raises(ESPNSchemaError, match="competitions"):
        parse_scoreboard(
            {"events": [{"id": "missing-fields", "date": "2026-08-04T00:00:00Z"}]},
            retrieved_at=RETRIEVED_AT,
        )
