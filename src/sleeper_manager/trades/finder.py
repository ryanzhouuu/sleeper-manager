"""Search for trades that suit both rosters, showing only fully simulated offers."""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sleeper_manager.trades.comparison import player_values
from sleeper_manager.trades.finder_candidates import Candidate
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.finder_rules import Tier, fit, tenths
from sleeper_manager.trades.finder_shortlist import shortlist
from sleeper_manager.trades.grading import VerdictCode, assumptions, grade_pair
from sleeper_manager.trades.models import TradeRequest, trade_payload
from sleeper_manager.trades.outlook import OutlookSettings
from sleeper_manager.trades.team_totals import TradeInputs, roster_players

MAX_OFFERS_LENGTH = 1_000_000
"""Characters of encoded offers, well inside what one D1 row can store."""
_PRIVATE_FIELDS = frozenset({"schema", "league_id", "user_id"})
_TIER_ORDER: dict[Tier, int] = {"strong": 0, "good": 1, "possible": 2}


@dataclass(frozen=True, slots=True)
class SearchLimits:
    """``penalty`` is in weekly points at a 25% value gap; seconds count from the start."""

    shortlist: int
    penalty: float
    shortlist_seconds: float
    total_seconds: float


DEFAULT_LIMITS = SearchLimits(
    shortlist=16, penalty=0.5, shortlist_seconds=90.0, total_seconds=200.0
)


def find_trades(
    request: FinderRequest,
    inputs: FinderInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
    limits: SearchLimits,
    started: float,
    clock: Callable[[], float],
) -> dict[str, Any]:
    """Shortlist by estimate, then grade each finalist like a manual offer."""
    found = shortlist(
        request,
        inputs,
        limit=limits.shortlist,
        weight=limits.penalty,
        team_scale=settings.team_scale,
        deadline=started + limits.shortlist_seconds,
        clock=clock,
    )
    ranked: list[tuple[tuple[object, ...], dict[str, Any]]] = []
    verified, longest = 0, 0.0
    for draft, swap in zip(found.offers, found.candidates, strict=True):
        began = clock()
        if began + longest > started + limits.total_seconds:
            break
        pair = inputs.pair(swap.opponent)
        grades = grade_pair(
            draft, pair, settings=settings, computed_at=computed_at, weekly=inputs.weekly
        )
        verified += 1
        longest = max(longest, clock() - began)
        tier = _tier(grades, swap, request.protected)
        if tier is None:
            continue
        mine, theirs = (_weekly_change(grade) for grade in grades)
        ranked.append(
            (
                rank_key(tier, mine, theirs, swap.band, limits.penalty, draft),
                {
                    "draft": _draft(draft),
                    "grades": list(grades),
                    "fit": tier,
                    "group": swap.group(request, inputs.values),
                    "totals": {"give": swap.give_total / 10, "get": swap.get_total / 10},
                    "disparity": _disparity(swap),
                    "assumptions": _assumptions(grades, pair),
                    "warnings": list(pair.warnings),
                },
            )
        )
    ranked.sort(key=lambda item: item[0])
    offers = _within_length([offer for _, offer in ranked])
    shown = dict.fromkeys(
        player for offer in offers for side in ("give", "get") for player in offer["draft"][side]
    )
    return {
        "schema": 1,
        "computed_at": computed_at.isoformat(),
        "data_from": inputs.league.data_from.isoformat(),
        "start_week": request.start_week,
        "player_values": player_values(
            tuple(shown), inputs.league.names, inputs.scores, inputs.best, inputs.prices
        ),
        "screened": found.screened,
        "verified": verified,
        "incomplete": found.out_of_time
        or verified < len(found.offers)
        or len(offers) < len(ranked),
        "warnings": _unpriced(inputs),
        "offers": offers,
    }


def rank_key(
    tier: Tier, mine: float, theirs: float, band: float, penalty: float, draft: TradeRequest
) -> tuple[object, ...]:
    """Tier always wins, then the smaller gain after its value penalty, then simplicity."""
    return (
        _TIER_ORDER[tier],
        -(min(mine, theirs) - penalty * band),
        len(draft.give) + len(draft.get),
        draft.their_roster_id,
        draft.give,
        draft.get,
    )


def _tier(
    grades: Sequence[dict[str, Any]], swap: Candidate, protected: Sequence[str]
) -> Tier | None:
    mine, theirs = ({p["id"] for p in grade["changes"]["dropped"]} for grade in grades)
    if mine & {*swap.get, *protected} or theirs & set(swap.give):
        return None
    first, second = (tenths(_weekly_change(grade)) for grade in grades)
    return fit(first, second, all(g["verdict"]["code"] == VerdictCode.HELPS for g in grades))


def _weekly_change(grade: dict[str, Any]) -> float:
    change: float = next(p["change"] for p in grade["periods"] if p["key"] == "all")
    return change


def _draft(offer: TradeRequest) -> dict[str, object]:
    return {k: v for k, v in trade_payload(offer).items() if k not in _PRIVATE_FIELDS}


def _disparity(swap: Candidate) -> float:
    top = max(swap.give_total, swap.get_total)
    return round(100 * abs(swap.give_total - swap.get_total) / top, 1)


def _assumptions(grades: Sequence[dict[str, Any]], pair: TradeInputs) -> list[dict[str, object]]:
    """The same players, in the same order, as a manual analysis lists."""
    traded = [player["id"] for grade in grades for player in grade["give"]]
    added = [player["id"] for grade in grades for player in grade["changes"]["added"]]
    involved = {*roster_players(pair.mine), *roster_players(pair.theirs), *added}
    return assumptions((*traded, *sorted(involved)), pair)


def _within_length(offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    length = 0
    for index, offer in enumerate(offers):
        length += len(json.dumps(offer))
        if length > MAX_OFFERS_LENGTH:
            return offers[:index]
    return offers


def _unpriced(inputs: FinderInputs) -> list[str]:
    if not inputs.unpriced:
        return []
    count = len(inputs.unpriced)
    subject = (
        "1 player without a value was" if count == 1 else f"{count} players without values were"
    )
    listed = ", ".join(inputs.league.names[player] for player in inputs.unpriced)
    return [f"{subject} left out: {listed}."]


__all__ = ("DEFAULT_LIMITS", "SearchLimits", "find_trades", "rank_key")
