"""Measure what a bounded trade search misses and what it costs, on synthetic leagues."""

import argparse
import json
import resource
import sys
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from itertools import combinations
from math import inf
from statistics import fmean
from typing import Any

from sleeper_manager.backtesting.trade_finder_league import (
    FULL_SLOTS,
    SMALL_SLOTS,
    synthetic_league,
)
from sleeper_manager.trades.finder import SearchLimits, find_trades, rank_key
from sleeper_manager.trades.finder_candidates import Candidate
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import FinderRequest, parse_finder_request
from sleeper_manager.trades.finder_rules import Tier, fit, tenths
from sleeper_manager.trades.finder_shortlist import shortlist
from sleeper_manager.trades.grading import grade_pair
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS

TOP_GROUPS = 5
REFERENCE_DEPTH = 2
WORKERS = 5
"""Leaves cores free, so timings are not distorted by contention."""
_NOW = datetime(2026, 12, 25, 18, tzinfo=UTC)
_UNLIMITED = 100_000


@dataclass(frozen=True, slots=True)
class Case:
    """One search; ``give`` and ``get`` are draft places on team 1 and on ``opponent``."""

    name: str
    seed: int
    sizes: tuple[int, ...]
    slots: tuple[str, ...]
    free_agents: int
    give: tuple[int, ...] = ()
    get: tuple[int, ...] = ()
    opponent: int | None = None
    expand: bool = False
    protected: tuple[int, ...] = ()
    held_out: bool = False

    def league(self) -> FinderInputs:
        return synthetic_league(self.seed, self.sizes, self.slots, free_agents=self.free_agents)

    def request(self, inputs: FinderInputs) -> FinderRequest:
        theirs = inputs.opponents[self.opponent].active if self.opponent else ()
        return parse_finder_request(
            {
                "league_id": "L",
                "user_id": "U",
                "my_roster_id": None,
                "their_roster_id": self.opponent,
                "start_week": inputs.league.weeks[0],
                "give": [inputs.mine.active[i] for i in self.give],
                "get": [theirs[i] for i in self.get],
                "expand_give": self.expand,
                "expand_get": self.expand,
                "protected": [inputs.mine.active[i] for i in self.protected],
            }
        )


@dataclass(frozen=True, slots=True)
class GradedOffer:
    opponent: int
    give: tuple[str, ...]
    get: tuple[str, ...]
    band: float
    gap: float
    fit: Tier | None
    group: str
    gains: tuple[float, float]
    grades: tuple[dict[str, Any], dict[str, Any]]


def recovery(reference: Sequence[str], found: Sequence[str], k: int) -> float | None:
    """Share of the reference's first ``k`` distinct groups among the first ``k`` found."""
    targets = set(list(dict.fromkeys(reference))[:k])
    shown = set(list(dict.fromkeys(found))[:k])
    return len(targets & shown) / len(targets) if targets else None


def exhaustive(
    request: FinderRequest, inputs: FinderInputs, computed_at: datetime
) -> list[GradedOffer]:
    """Grade every legal pair from plain loops, sharing no generation or parity code."""
    values = inputs.values
    graded = []
    for opponent, team in inputs.opponents.items():
        for give in _every_package(inputs.mine.active, request.give, request.expand_give):
            if set(give) & set(request.protected):
                continue
            for get in _every_package(team.active, request.get, request.expand_get):
                sent, received = (sum(values[p] or 0.0 for p in side) for side in (give, get))
                top = max(sent, received)
                gap = abs(sent - received) / top if min(sent, received) > 0.01 else 1.0
                if gap > 0.25 + 1e-9:
                    continue
                band = min(max((gap - 0.10) / 0.15, 0.0), 1.0)
                swap = Candidate(opponent, give, get, tenths(sent), tenths(received), band)
                graded.append(_graded(request, inputs, swap, computed_at))
    return graded


def top_groups(offers: Sequence[GradedOffer], penalty: float) -> list[str]:
    return [offer.group for offer in _ranked(offers, penalty)]


def small_cases() -> list[Case]:
    """Small enough to grade every eligible offer."""
    cases = []
    for seed in range(8):
        shared: dict[str, Any] = {
            "seed": seed,
            "sizes": (6, 5, 5, 5),
            "slots": SMALL_SLOTS,
            "free_agents": 6,
            "held_out": seed >= 5,
        }
        cases += [
            Case("shop one", give=(seed % 3,), **shared),
            Case("target and expand", get=(1,), opponent=2 + seed % 3, expand=True, **shared),
            Case("shop and protect", give=(2, 3), protected=(0,), **shared),
        ]
    return cases


def scale_cases() -> list[Case]:
    """A full league, including the broadest search and deliberately poor ones."""
    full: dict[str, Any] = {"sizes": (15,) * 12, "slots": FULL_SLOTS, "free_agents": 60}
    uneven = (15, 13, 15, 14, 15, 12, 15, 15, 14, 13, 15, 15)
    return [
        Case("shop and expand, whole league", 12, give=(4,), expand=True, **full),
        Case("shop one, whole league", 11, give=(3,), **full),
        Case("target and expand", 13, get=(2,), opponent=5, expand=True, **full),
        Case("both sides, expand", 14, give=(3,), get=(3,), opponent=4, expand=True, **full),
        Case("three for open", 15, give=(4, 6, 8), **full),
        Case("low-value package", 16, give=(12,), **full),
        Case("star with no match", 17, give=(0,), get=(14,), opponent=3, **full),
        Case("uneven rosters", 18, uneven, FULL_SLOTS, 60, give=(5,), protected=(0, 14)),
    ]


def run_small(case: Case, limits: Sequence[int], penalties: Sequence[float]) -> dict[str, Any]:
    inputs = case.league()
    request = case.request(inputs)
    reference = exhaustive(request, inputs, _NOW)
    known = {(offer.opponent, offer.give, offer.get): offer for offer in reference}
    _check_agreement(known, _search(request, inputs, max(limits), penalties[0]))
    strong = {offer.group for offer in reference if offer.fit == "strong"}
    rows = []
    for penalty in penalties:
        swaps, _ = _shortlisted(request, inputs, _UNLIMITED, penalty)
        offers = [known[swap.opponent, swap.give, swap.get] for swap in swaps]
        for limit in (*limits, _UNLIMITED):
            found = top_groups(offers[:limit], penalty)
            rows.append(
                {
                    "limit": limit,
                    "penalty": penalty,
                    "recovery": recovery(top_groups(reference, penalty), found, TOP_GROUPS),
                    "missed_strong_groups": len(strong - set(found)),
                    "verified": len(offers[:limit]),
                }
            )
    return {
        "case": case.name,
        "seed": case.seed,
        "held_out": case.held_out,
        "eligible": len(reference),
        "strong_groups": len(strong),
        "qualifying_groups": len(set(top_groups(reference, 0.0))),
        "rows": rows,
    }


def run_scale(case: Case, limits: Sequence[int], penalties: Sequence[float]) -> dict[str, Any]:
    """The reference is a deeper shortlist, since grading every eligible offer is impractical."""
    inputs = case.league()
    request = case.request(inputs)
    began = time.perf_counter()
    result = _search(request, inputs, max(limits), penalties[len(penalties) // 2])
    seconds = time.perf_counter() - began
    known: dict[Candidate, GradedOffer] = {}
    rows = []
    for penalty in penalties:
        swaps, shortlist_seconds = _shortlisted(
            request, inputs, max(limits) * REFERENCE_DEPTH, penalty
        )
        for swap in swaps:
            if swap not in known:
                known[swap] = _graded(request, inputs, swap, _NOW)
        offers = [known[swap] for swap in swaps]
        reference = _ranked(offers, penalty)
        strong = {offer.group for offer in reference if offer.fit == "strong"}
        for limit in limits:
            found = _ranked(offers[:limit], penalty)
            groups = [offer.group for offer in found]
            leaders = [o for i, o in enumerate(found) if o.group not in groups[:i]][:TOP_GROUPS]
            rows.append(
                {
                    "limit": limit,
                    "penalty": penalty,
                    "recovery": recovery([offer.group for offer in reference], groups, TOP_GROUPS),
                    "missed_strong_groups": len(strong - set(groups)),
                    "groups": len(set(groups)),
                    "fits": [offer.fit for offer in leaders],
                    "opponents": len({offer.opponent for offer in found}),
                    "mean_gap": _mean([offer.gap for offer in leaders]),
                    "mean_smaller_gain": _mean([min(offer.gains) for offer in leaders]),
                    "shortlist_seconds": round(shortlist_seconds, 1),
                }
            )
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "case": case.name,
        "screened": result["screened"],
        "verified": result["verified"],
        "offers": len(result["offers"]),
        "search_seconds": round(seconds, 1),
        "kilobytes": round(len(json.dumps(result)) / 1000),
        "peak_megabytes": round(peak / (1e6 if sys.platform == "darwin" else 1e3)),
        "rows": rows,
    }


def _shortlisted(
    request: FinderRequest, inputs: FinderInputs, limit: int, penalty: float
) -> tuple[tuple[Candidate, ...], float]:
    """A smaller limit keeps a prefix of this order, so one pass covers every limit."""
    began = time.perf_counter()
    found = shortlist(
        request,
        inputs,
        limit=limit,
        weight=penalty,
        settings=DEFAULT_SETTINGS,
        deadline=inf,
        clock=time.perf_counter,
    )
    return found.candidates, time.perf_counter() - began


def _every_package(
    roster: Sequence[str], required: Sequence[str], expand: bool
) -> list[tuple[str, ...]]:
    sizes = range(1, 4) if expand or not required else (len(required),)
    return [
        pack
        for size in sizes
        for pack in combinations(sorted(roster), size)
        if set(required) <= set(pack)
    ]


def _graded(
    request: FinderRequest, inputs: FinderInputs, swap: Candidate, now: datetime
) -> GradedOffer:
    grades = grade_pair(
        swap.offer(request, inputs),
        inputs.pair(swap.opponent),
        settings=DEFAULT_SETTINGS,
        computed_at=now,
        weekly=inputs.weekly,
    )
    mine, theirs = (_overall(grade) for grade in grades)
    dropped = {p["id"] for grade in grades for p in grade["changes"]["dropped"]}
    lost = dropped & {*swap.give, *swap.get, *request.protected}
    helps = all(grade["verdict"]["code"] == "helps" for grade in grades)
    return GradedOffer(
        swap.opponent,
        swap.give,
        swap.get,
        swap.band,
        1 - min(swap.give_total, swap.get_total) / max(swap.give_total, swap.get_total),
        None if lost else fit(tenths(mine), tenths(theirs), helps),
        swap.group(request, inputs.values),
        (mine, theirs),
        grades,
    )


def _ranked(offers: Sequence[GradedOffer], penalty: float) -> list[GradedOffer]:
    def order(offer: GradedOffer) -> tuple[object, ...]:
        assert offer.fit is not None
        swap = Candidate(offer.opponent, offer.give, offer.get, 0, 0, offer.band)
        return rank_key(offer.fit, *offer.gains, penalty, swap)

    return sorted((offer for offer in offers if offer.fit), key=order)


def _search(
    request: FinderRequest, inputs: FinderInputs, limit: int, penalty: float
) -> dict[str, Any]:
    started = time.monotonic()
    return find_trades(
        request,
        inputs,
        settings=DEFAULT_SETTINGS,
        computed_at=_NOW,
        limits=SearchLimits(limit, penalty, 1e6, 2e6),
        started=started,
        clock=time.monotonic,
    )


def _check_agreement(
    known: Mapping[tuple[int, tuple[str, ...], tuple[str, ...]], GradedOffer],
    result: dict[str, Any],
) -> None:
    for offer in result["offers"]:
        draft = offer["draft"]
        match = known[draft["their_roster_id"], tuple(draft["give"]), tuple(draft["get"])]
        if match.fit != offer["fit"] or list(match.grades) != offer["grades"]:
            raise AssertionError("The search disagrees with exhaustive grading")


def _overall(grade: dict[str, Any]) -> float:
    change: float = grade["periods"][-1]["change"]
    return change


def _mean(values: Sequence[float]) -> float | None:
    return round(fmean(values), 3) if values else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("small", "scale"), required=True)
    parser.add_argument("--limits", default="8,16,32")
    parser.add_argument("--weights", default="0.25,0.5,1")
    options = parser.parse_args()
    run, cases = (
        (run_small, small_cases()) if options.suite == "small" else (run_scale, scale_cases())
    )
    job = partial(
        run,
        limits=[int(item) for item in options.limits.split(",")],
        penalties=[float(item) for item in options.weights.split(",")],
    )
    with ProcessPoolExecutor(WORKERS, max_tasks_per_child=1) as pool:
        for report in pool.map(job, cases):
            print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()


__all__ = (
    "Case",
    "GradedOffer",
    "exhaustive",
    "recovery",
    "run_scale",
    "run_small",
    "scale_cases",
    "small_cases",
    "top_groups",
)
