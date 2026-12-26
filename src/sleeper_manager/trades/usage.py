"""Count how people use the trade tools.

People who share one result each count as having run it, but only whoever started the job
carries its compute time and its failure.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from statistics import median
from typing import Any

from sleeper_manager.trades.weeks import FANTASY_ZONE

TOOLS = ("offer", "search")
_FAILURES_SHOWN = 5
_WANTED_SHOWN = 10


@dataclass(frozen=True, slots=True)
class Run:
    """One person's request. ``roster_id`` is their own team, even in a deal between others."""

    member_id: str
    name: str
    tool: str
    roster_id: int
    started: bool
    ran_at: datetime
    state: str
    error: str | None
    request: Mapping[str, Any]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @property
    def failed(self) -> bool:
        return self.started and self.state == "failed"

    @property
    def compute_seconds(self) -> float:
        """A job that never reported back has no finish, so it adds nothing."""
        if not self.started or self.started_at is None or self.finished_at is None:
            return 0
        return (self.finished_at - self.started_at).total_seconds()

    @property
    def wait_seconds(self) -> float | None:
        """None unless this person actually waited for a finished result."""
        if self.state != "done" or self.finished_at is None or self.finished_at <= self.ran_at:
            return None
        return (self.finished_at - self.ran_at).total_seconds()


def summarize(runs: Sequence[Run], value_seconds: float) -> dict[str, object]:
    """``value_seconds`` is player value updates, which nobody in particular starts."""
    return {
        "offers": sum(run.tool == "offer" for run in runs),
        "searches": sum(run.tool == "search" for run in runs),
        "failed": sum(run.failed for run in runs),
        "compute_seconds": _seconds(runs) + value_seconds,
        "value_seconds": value_seconds,
        "people": _people(runs),
        "waits": [_waits(tool, [run for run in runs if run.tool == tool]) for tool in TOOLS],
        "failures": _failures(runs),
        "wanted": _wanted(runs),
    }


def range_start(name: str, now: datetime) -> datetime | None:
    """When the "week" or "season" being counted began; a season has no limit."""
    if name == "season":
        return None
    if name != "week":
        raise ValueError(f"Unknown range {name!r}")
    today = now.astimezone(FANTASY_ZONE).date()
    monday = today - timedelta(days=today.weekday())
    return datetime.combine(monday, time(), FANTASY_ZONE).astimezone(UTC)


def deal(request: Mapping[str, Any]) -> dict[str, object]:
    """How many teams a request names, and its players when there is one pair of sides."""
    if request.get("mode") == "multi":
        return {"teams": len(request["sides"]), "give": [], "get": []}
    return {"teams": 2, "give": list(request["give"]), "get": list(request["get"])}


def _seconds(runs: Iterable[Run]) -> float:
    return sum(run.compute_seconds for run in runs)


def _people(runs: Sequence[Run]) -> list[dict[str, object]]:
    by_person: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        by_person[run.member_id].append(run)
    people = []
    for member_id, theirs in by_person.items():
        offers, searches = ([run for run in theirs if run.tool == tool] for tool in TOOLS)
        people.append(
            {
                "id": member_id,
                "name": theirs[0].name,
                "offers": len(offers),
                "offer_seconds": _seconds(offers),
                "searches": len(searches),
                "search_seconds": _seconds(searches),
            }
        )
    return people


def _waits(tool: str, runs: Sequence[Run]) -> dict[str, object]:
    waits = [wait for run in runs if (wait := run.wait_seconds) is not None]
    return {
        "tool": tool,
        "typical_seconds": median(waits) if waits else None,
        "longest_seconds": max(waits, default=None),
        "failed": sum(run.failed for run in runs),
    }


def _failures(runs: Sequence[Run]) -> list[dict[str, object]]:
    failed = sorted((run for run in runs if run.failed), key=lambda run: run.ran_at, reverse=True)
    return [
        {
            "name": run.name,
            "tool": run.tool,
            "ran_at": run.ran_at.isoformat(),
            "reason": run.error,
            **deal(run.request),
        }
        for run in failed[:_FAILURES_SHOWN]
    ]


def _wanted(runs: Sequence[Run]) -> list[dict[str, object]]:
    people: dict[str, set[str]] = defaultdict(set)
    times: dict[str, int] = defaultdict(int)
    for run in runs:
        for player in _incoming(run):
            people[player].add(run.member_id)
            times[player] += 1
    ranked = sorted(people, key=lambda player: (-len(people[player]), -times[player], player))
    return [
        {"id": player, "people": len(people[player]), "times": times[player]}
        for player in ranked[:_WANTED_SHOWN]
    ]


def _incoming(run: Run) -> Sequence[str]:
    """Players this deal would bring to the person's own team."""
    request = run.request
    sides: Sequence[Mapping[str, Any]] = request.get("sides") or (
        {"roster_id": request.get("my_roster_id"), "get": request.get("get")},
        {
            "roster_id": request.get("their_roster_id") if run.tool == "offer" else None,
            "get": request.get("give"),
        },
    )
    return next((side["get"] for side in sides if side["roster_id"] == run.roster_id), ())


__all__ = ("TOOLS", "Run", "deal", "range_start", "summarize")
