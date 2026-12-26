"""Who used what, how long it took, and which players people went after."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from sleeper_manager.trades.usage import Run, range_start, summarize

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
OFFER: dict[str, Any] = {"my_roster_id": 3, "their_roster_id": 6, "give": ["x"], "get": ["a"]}
SEARCH: dict[str, Any] = {**OFFER, "mode": "finder", "their_roster_id": None, "get": []}


def run(
    who: str = "sam",
    *,
    tool: str = "offer",
    started: bool = True,
    asked: float = 0,
    begins: float | None = 5,
    ends: float | None = 25,
    state: str = "done",
    error: str | None = None,
    roster: int = 3,
    request: Mapping[str, Any] = OFFER,
) -> Run:
    """Times are seconds after NOW."""

    def at(seconds: float | None) -> datetime | None:
        return None if seconds is None else NOW + timedelta(seconds=seconds)

    return Run(
        member_id=who,
        name=who.title(),
        tool=tool,
        roster_id=roster,
        started=started,
        ran_at=NOW + timedelta(seconds=asked),
        state=state,
        error=error,
        request=request,
        created_at=NOW,
        started_at=at(begins),
        finished_at=at(ends),
    )


def _people(*runs: Run) -> dict[str, Any]:
    found: Any = summarize(runs, 0)["people"]
    return {person["id"]: person for person in found}


def _wait(tool: str, *runs: Run) -> tuple[float | None, float | None, int]:
    waits: Any = summarize(runs, 0)["waits"]
    (row,) = (wait for wait in waits if wait["tool"] == tool)
    return row["typical_seconds"], row["longest_seconds"], row["failed"]


def _wanted(*runs: Run) -> list[tuple[str, int, int]]:
    found: Any = summarize(runs, 0)["wanted"]
    return [(player["id"], player["people"], player["times"]) for player in found]


def test_nothing_run_is_all_zeroes() -> None:
    assert summarize([], 0) == {
        "offers": 0,
        "searches": 0,
        "failed": 0,
        "compute_seconds": 0,
        "value_seconds": 0,
        "people": [],
        "waits": [
            {"tool": tool, "typical_seconds": None, "longest_seconds": None, "failed": 0}
            for tool in ("offer", "search")
        ],
        "failures": [],
        "wanted": [],
    }


def test_shared_result_counts_for_both_but_costs_once() -> None:
    broken = {"state": "failed", "error": "crashed"}
    runs = [run("sam", **broken), run("ana", started=False, asked=3, **broken)]  # type: ignore[arg-type]

    summary = summarize(runs, 0)

    assert (summary["offers"], summary["failed"], summary["compute_seconds"]) == (2, 1, 20)
    assert len(summary["failures"]) == 1  # type: ignore[arg-type]
    people = _people(*runs)
    assert (people["sam"]["offers"], people["sam"]["offer_seconds"]) == (1, 20)
    assert (people["ana"]["offers"], people["ana"]["offer_seconds"]) == (1, 0)


def test_people_split_their_compute_by_tool() -> None:
    search = run("sam", tool="search", begins=10, ends=70, request=SEARCH)

    assert _people(run("sam"), run("sam"), search) == {
        "sam": {
            "id": "sam",
            "name": "Sam",
            "offers": 2,
            "offer_seconds": 40,
            "searches": 1,
            "search_seconds": 60,
        }
    }


def test_total_compute_includes_value_updates() -> None:
    summary = summarize([run()], 42.5)

    assert (summary["compute_seconds"], summary["value_seconds"]) == (62.5, 42.5)


def test_failed_jobs_count_their_compute_but_not_their_wait() -> None:
    crashed = run(state="failed", error="crashed")

    assert summarize([crashed], 0)["compute_seconds"] == 20
    assert _wait("offer", crashed) == (None, None, 1)


@pytest.mark.parametrize(
    ("begins", "ends", "error"), [(5, None, "timed_out"), (None, 1, "not_queued")]
)
def test_abandoned_and_unqueued_jobs_fail_without_compute(
    begins: float | None, ends: float | None, error: str
) -> None:
    summary = summarize([run(state="failed", error=error, begins=begins, ends=ends)], 0)

    assert (summary["failed"], summary["compute_seconds"]) == (1, 0)


def test_unfinished_jobs_have_no_compute_or_wait_yet() -> None:
    running = run(state="running", ends=None)

    summary = summarize([running], 0)
    assert (summary["offers"], summary["failed"], summary["compute_seconds"]) == (1, 0, 0)
    assert _wait("offer", running) == (None, None, 0)


def test_refused_offers_are_not_failures() -> None:
    """A refusal is a finished job whose result explains itself."""
    summary = summarize([run(state="done")], 0)

    assert (summary["failed"], summary["failures"]) == (0, [])


def test_typical_wait_is_the_median_from_asking() -> None:
    runs = [run(begins=1, ends=seconds) for seconds in (90, 10, 20)]

    assert _wait("offer", *runs) == (20, 90, 0)
    assert _wait("search", *runs) == (None, None, 0)


def test_waits_skip_results_that_were_already_there() -> None:
    late = run("ana", started=False, asked=15)
    ready = run("lee", started=False, asked=300)

    assert _wait("offer", run(), late, ready) == (17.5, 25, 0)


def test_failures_are_the_newest_five_with_what_was_asked() -> None:
    runs = [
        run(state="failed", error="crashed", asked=second, request={**OFFER, "give": [str(second)]})
        for second in range(6)
    ]
    sides = [{"roster_id": team, "give": ["x"], "get": ["a"]} for team in (3, 6, 7)]
    deal = run(
        state="failed", error="timed_out", asked=9, request={"mode": "multi", "sides": sides}
    )

    failures: Any = summarize([*runs, deal], 0)["failures"]

    assert failures[0] == {
        "name": "Sam",
        "tool": "offer",
        "ran_at": (NOW + timedelta(seconds=9)).isoformat(),
        "reason": "timed_out",
        "teams": 3,
        "give": [],
        "get": [],
    }
    assert [failure["give"] for failure in failures[1:]] == [["5"], ["4"], ["3"], ["2"]]
    assert (failures[1]["teams"], failures[1]["get"]) == (2, ["a"])


def test_wanted_players_are_ranked_by_people_first() -> None:
    often = [run("sam", request={**OFFER, "get": ["z"]})] * 9
    both = [run(who, request={**OFFER, "get": ["b", "a"]}) for who in ("ana", "lee")]
    twice = [run("ana", request={**OFFER, "get": ["b"]})]

    assert _wanted(*often, *both, *twice) == [("b", 2, 3), ("a", 2, 2), ("z", 1, 9)]


def test_wanted_stops_at_ten_in_a_stable_order() -> None:
    get = [str(number) for number in range(19, 7, -1)]

    assert [player for player, _, _ in _wanted(run(request={**OFFER, "get": get}))] == sorted(get)[
        :10
    ]


SIDES = [
    {"roster_id": 6, "give": ["a"], "get": ["x"], "drops": []},
    {"roster_id": 3, "give": ["x"], "get": ["z"], "drops": []},
    {"roster_id": 7, "give": ["z"], "get": ["a"], "drops": []},
]


@pytest.mark.parametrize(
    ("roster", "request_", "players"),
    [
        (3, OFFER, ["a"]),
        (6, OFFER, ["x"]),
        (7, OFFER, []),
        (3, {"mode": "multi", "sides": SIDES}, ["z"]),
        (9, {"mode": "multi", "sides": SIDES}, []),
        (3, {**SEARCH, "their_roster_id": 6, "get": ["a"]}, ["a"]),
        (6, {**SEARCH, "their_roster_id": 6, "get": ["a"]}, []),
        (3, SEARCH, []),
    ],
)
def test_wanted_follows_the_persons_own_team(
    roster: int, request_: Mapping[str, Any], players: list[str]
) -> None:
    tool = "search" if request_.get("mode") == "finder" else "offer"

    assert [p for p, _, _ in _wanted(run(roster=roster, tool=tool, request=request_))] == players


def test_week_starts_monday_in_eastern_time() -> None:
    before = datetime(2026, 12, 21, 4, 59, tzinfo=UTC)
    monday = datetime(2026, 12, 21, 5, tzinfo=UTC)

    assert range_start("week", before) == monday - timedelta(weeks=1)
    assert range_start("week", monday) == range_start("week", NOW) == monday
    assert range_start("season", NOW) is None


def test_week_start_follows_the_clock_change() -> None:
    """The clocks go back on Sunday, November 1, 2026."""
    assert range_start("week", datetime(2026, 11, 1, 20, tzinfo=UTC)) == datetime(
        2026, 10, 26, 4, tzinfo=UTC
    )
    assert range_start("week", datetime(2026, 11, 3, tzinfo=UTC)) == datetime(
        2026, 11, 2, 5, tzinfo=UTC
    )


def test_unknown_range_is_an_error() -> None:
    with pytest.raises(ValueError):
        range_start("month", NOW)
