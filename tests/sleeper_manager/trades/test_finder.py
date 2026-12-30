"""A search returns only offers graded exactly as a manual analysis would grade them."""

import json
from dataclasses import replace
from itertools import count
from typing import Any

import pytest

from sleeper_manager.trades import finder, finder_shortlist
from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.finder import SearchLimits, find_trades, rank_key
from sleeper_manager.trades.finder_candidates import Candidate
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import TradeRequest, parse_trade_request
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, OutlookSettings
from sleeper_manager.trades.pending_trade import PendingTrade, TradeSide
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources
from tests.sleeper_manager.trades.finder_fixture import FIXTURE, LEVELS, TEAMS, finder_fixture
from tests.sleeper_manager.trades.finder_support import FINDER, league, search
from tests.sleeper_manager.trades.support import CERTAIN
from tests.sleeper_manager.trades.test_job import _run

LIMITS = SearchLimits(shortlist=12, penalty=0.5, shortlist_seconds=1e9, total_seconds=2e9)


def _league(**changes: Any) -> FinderInputs:
    options = {"slots": ("PG", "UTIL", "UTIL"), "active_limit": 4, **changes}
    return league(TEAMS, LEVELS, **options)


def _find(
    request: FinderRequest,
    inputs: FinderInputs,
    *,
    limits: SearchLimits = LIMITS,
    settings: OutlookSettings = CERTAIN,
    step: float = 0.0,
) -> dict[str, Any]:
    """``step`` is how many seconds pass at every clock read."""
    ticks = count()
    return find_trades(
        request,
        inputs,
        settings=settings,
        computed_at=NOW,
        limits=limits,
        started=0.0,
        clock=lambda: next(ticks) * step,
    )


@pytest.fixture(scope="module")
def complete() -> dict[str, Any]:
    """One uninterrupted search, shared because grading every finalist is slow."""
    return _find(search(give=["a"], expand_give=True), _league())


def _draft(offer: dict[str, Any]) -> TradeRequest:
    parsed = parse_trade_request({"schema": 1, "league_id": "L", "user_id": "U", **offer["draft"]})
    assert isinstance(parsed, TradeRequest)
    return parsed


def test_drafts_leave_out_the_searchs_pending_trades() -> None:
    trade = PendingTrade("t1", 11, 10, NOW, (TradeSide(7, ("p",), ()), TradeSide(3, (), ("p",))))
    request = replace(search(give=["a"]), pending=(trade,))

    result = _find(request, _league(), limits=replace(LIMITS, shortlist=3))

    assert result["offers"]
    assert all("pending" not in offer["draft"] for offer in result["offers"])


@pytest.mark.parametrize("settings", [CERTAIN, DEFAULT_SETTINGS])
def test_each_offer_equals_a_manual_analysis_of_its_draft(settings: OutlookSettings) -> None:
    inputs = _league()
    result = _find(
        search(give=["a"], expand_give=True),
        inputs,
        settings=settings,
        limits=replace(LIMITS, shortlist=5),
    )

    assert result["offers"]
    for offer in result["offers"]:
        draft = _draft(offer)
        manual: dict[str, Any] = compare(
            draft, inputs.pair(draft.their_roster_id), settings=settings, computed_at=NOW
        )
        mine, theirs = offer["grades"]
        for key in ("periods", "verdict", "estimates", "simulations", "give", "get"):
            assert mine[key] == manual[key]
        assert mine["changes"] == manual["changes"]["mine"]
        assert theirs["changes"] == manual["changes"]["theirs"]
        assert offer["assumptions"] == manual["assumptions"]
        assert offer["warnings"] == manual["warnings"]
        assert (mine["roster_id"], theirs["roster_id"]) == (6, draft.their_roster_id)


def test_result_holds_only_public_fields() -> None:
    result = _find(search(give=["a"]), _league())

    assert set(result) == {
        "schema",
        "computed_at",
        "data_from",
        "start_week",
        "player_values",
        "screened",
        "verified",
        "incomplete",
        "warnings",
        "offers",
    }
    offer = result["offers"][0]
    assert set(offer) == {
        "draft",
        "grades",
        "fit",
        "group",
        "totals",
        "disparity",
        "assumptions",
        "warnings",
    }
    assert set(offer["draft"]) == {
        "their_roster_id",
        "give",
        "get",
        "my_drops",
        "their_drops",
        "returns",
        "start_week",
    }
    assert offer["totals"] == {"give": 36.0, "get": 40.0}
    assert offer["disparity"] == 10.0
    shown = {p for o in result["offers"] for p in (*o["draft"]["give"], *o["draft"]["get"])}
    assert set(result["player_values"]["trade_values"]) == shown
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_owners_team_is_named_only_when_it_is_not_the_searching_one() -> None:
    inputs = replace(_league(), owner=3)

    offer = _find(search(give=["a"], my_roster_id=6), inputs)["offers"][0]

    assert offer["draft"]["my_roster_id"] == 6
    assert offer["grades"][0]["verdict"]["text"].startswith("Mine projects")


def test_only_qualifying_offers_are_listed_but_all_are_counted() -> None:
    inputs = league({6: ("a",), 3: ("x",)}, {"a": 30.0, "x": 31.0}, slots=("PG",), active_limit=1)

    result = _find(search(give=["a"]), inputs)

    assert (result["screened"], result["verified"], result["offers"]) == (1, 1, [])
    assert result["incomplete"] is False


@pytest.mark.parametrize(("off_limits", "listed"), [([], True), (["w"], False)])
def test_no_finished_offer_drops_an_opponents_untouchable(
    off_limits: list[str], listed: bool
) -> None:
    levels = {
        **{"a": 20.0, "b": 20.0, "c": 18.0, "d": 17.0},
        **{"x": 36.0, "y": 2.0, "z": 1.0, "w": 0.5},
    }
    teams = {6: ("a", "b", "c", "d"), 3: ("x", "y", "z", "w")}
    inputs = league(teams, levels, slots=("PG", "UTIL", "UTIL"), active_limit=4)

    offers = _find(search(give=["a", "b"], off_limits=off_limits), inputs)["offers"]

    drafts = [(offer["draft"]["give"], offer["draft"]["get"]) for offer in offers]
    assert ((["a", "b"], ["x"]) in drafts) is listed


def test_the_final_check_catches_an_untouchable_the_estimate_missed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The full simulation settles rosters again, so it applies the rule again."""
    levels = {
        **{"a": 20.0, "b": 20.0, "c": 18.0, "d": 17.0},
        **{"x": 36.0, "y": 2.0, "z": 1.0, "w": 0.5},
    }
    teams = {6: ("a", "b", "c", "d"), 3: ("x", "y", "z", "w")}
    inputs = league(teams, levels, slots=("PG", "UTIL", "UTIL"), active_limit=4)
    monkeypatch.setattr(finder_shortlist, "acceptable_drops", lambda *_: True)

    result = _find(
        search(give=["a", "b"], get=["x"], their_roster_id=3, expand_get=False, off_limits=["w"]),
        inputs,
    )

    assert (result["verified"], result["offers"]) == (1, [])


def test_offers_are_ordered_and_groups_keep_every_alternative(complete: dict[str, Any]) -> None:
    order = {"strong": 0, "good": 1}
    tiers = [order[offer["fit"]] for offer in complete["offers"]]

    assert tiers == sorted(tiers)
    groups = [offer["group"] for offer in complete["offers"]]
    assert len(set(groups)) < len(groups)


def test_tier_wins_then_gain_penalty_size_and_ids() -> None:
    def key(
        tier: str = "good", a: float = 3.0, b: float = 2.0, band: float = 0.0, **changes: Any
    ) -> tuple[object, ...]:
        fields = {"opponent": 3, "give": ("a",), "get": ("x",), **changes}
        swap = Candidate(give_total=0, get_total=0, band=band, **fields)
        return rank_key(tier, a, b, 0.5, swap)  # type: ignore[arg-type]

    assert key("strong", 1.1, 1.1, 1.0) < key("good", 9.0, 1.0)
    assert key(a=2.0, b=9.0) == key(a=9.0, b=2.0)
    assert key(b=2.5) < key(b=2.0)
    assert key(band=0.0) < key(band=0.1) < key(band=1.0)
    assert key() < key(get=("x", "y"))
    assert key() < key(opponent=7)
    assert key() < key(give=("b",))


def test_time_running_out_between_offers_keeps_verified_ones(complete: dict[str, Any]) -> None:
    limits = replace(LIMITS, total_seconds=1.0, shortlist_seconds=1e9)
    stopped = _find(search(give=["a"], expand_give=True), _league(), limits=limits, step=1.0)

    assert complete["incomplete"] is False
    assert stopped["incomplete"] is True
    assert stopped["verified"] < complete["verified"]


def test_time_running_out_while_screening_still_verifies_what_was_found() -> None:
    limits = replace(LIMITS, shortlist_seconds=6.0)

    stopped = _find(search(give=["a"], expand_give=True), _league(), limits=limits, step=1.0)

    assert stopped["incomplete"] is True
    assert stopped["verified"] > 0


def test_ordinary_shortlist_cap_is_not_incomplete() -> None:
    result = _find(
        search(give=["a"], expand_give=True), _league(), limits=replace(LIMITS, shortlist=1)
    )

    assert (result["verified"], result["incomplete"]) == (1, False)


def test_output_limit_keeps_the_best_offers(
    complete: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    size = len(json.dumps(complete["offers"][0]))
    monkeypatch.setattr(finder, "MAX_OFFERS_LENGTH", int(size * 1.5))

    trimmed = _find(search(give=["a"], expand_give=True), _league())

    assert trimmed["offers"] == complete["offers"][:1]
    assert trimmed["incomplete"] is True
    assert trimmed["verified"] == complete["verified"]


def test_players_without_a_value_are_explained() -> None:
    inputs = replace(_league(), unpriced=("w",))

    assert _find(search(give=["a"]), inputs)["warnings"] == [
        "1 player without a value was left out: Player w."
    ]


def test_web_fixture_is_what_the_search_returns() -> None:
    """Regenerate with ``python -m tests.sleeper_manager.trades.finder_fixture``."""
    assert json.loads(FIXTURE.read_text()) == finder_fixture()


def test_job_runs_a_search_end_to_end() -> None:
    code, result = _run(FakeSources(), FINDER)

    assert code == 0 and result["schema"] == 1
    assert result["verified"] >= len(result["offers"])
    assert "league_id" not in json.dumps(result)
    assert any("No Estimate" in warning for warning in result["warnings"])


def test_job_accepts_a_search_with_both_sides_chosen() -> None:
    payload = {**FINDER, "their_roster_id": 3, "get": ["x"], "expand_get": False}

    _, result = _run(FakeSources(), payload)

    assert result["screened"] == 1
    assert "periods" not in result


def test_job_refuses_a_search_for_a_player_who_moved() -> None:
    sources = FakeSources()
    sources.rosters[0]["players"] = ["b", "c"]

    assert _run(sources, FINDER)[1]["error"]["code"] == "roster_changed"


def test_repeat_search_is_identical() -> None:
    limits = replace(LIMITS, shortlist=4)
    first, second = (
        _find(search(give=["a"]), _league(), settings=DEFAULT_SETTINGS, limits=limits)
        for _ in range(2)
    )

    assert first["verified"] > 0
    assert first == second
