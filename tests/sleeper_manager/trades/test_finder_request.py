"""A finder search is read strictly and can never be mistaken for an offer."""

import json

import pytest

from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import TradeRefusal, parse_trade_request, trade_payload
from tests.sleeper_manager.trades.fake_sources import FakeSources
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request
from tests.sleeper_manager.trades.test_job import _run


def _parse(**changes: object) -> FinderRequest:
    parsed = parse_trade_request({**FINDER, **changes})
    assert isinstance(parsed, FinderRequest)
    return parsed


def test_search_round_trips_through_the_job_format() -> None:
    assert trade_payload(parse_trade_request(FINDER)) == FINDER


def test_owner_and_opponent_are_optional_when_shopping() -> None:
    search = _parse(my_roster_id=None, their_roster_id=None)

    assert (search.my_roster_id, search.their_roster_id) == (None, None)


def test_selection_order_does_not_change_the_search() -> None:
    first = _parse(give=["b", "a"], protected=["d", "c"])

    assert first == _parse(give=["a", "b"], protected=["c", "d"])
    assert first.give == ("a", "b")


def test_an_empty_side_is_open_and_a_full_side_is_fixed() -> None:
    search = _parse(give=["a", "c", "d"], expand_give=True, expand_get=False)

    assert (search.expand_give, search.expand_get) == (False, True)


def test_each_side_expands_independently() -> None:
    search = _parse(their_roster_id=3, get=["x"], expand_give=True, expand_get=False)

    assert (search.expand_give, search.expand_get) == (True, False)


@pytest.mark.parametrize(
    "change",
    [
        {"give": []},
        {"give": ["a", "a"]},
        {"give": "a"},
        {"give": [1]},
        {"give": ["a", "c", "d", "e"]},
        {"their_roster_id": 3, "get": ["v", "w", "x", "y"]},
        {"their_roster_id": 3, "get": ["a"]},
        {"get": ["x"]},
        {"protected": ["a"]},
        {"protected": ["c", "c"]},
        {"their_roster_id": 3, "get": ["x"], "protected": ["x"]},
        {"their_roster_id": 6},
        {"their_roster_id": "3"},
        {"their_roster_id": 0},
        {"my_roster_id": True},
        {"my_roster_id": -1},
        {"expand_give": "false"},
        {"expand_get": None},
        {"start_week": "11"},
        {"start_week": True},
        {"league_id": ""},
        {"my_drops": ["b"]},
        {"their_drops": ["y"]},
        {"returns": {"a": "2027-01-09"}},
        {"sides": [{"roster_id": 3}]},
    ],
)
def test_unusable_search_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        parse_trade_request({**FINDER, **change})

    assert refusal.value.code == "invalid_request"


def test_older_offers_serialize_byte_for_byte() -> None:
    assert json.dumps(trade_payload(request())) == (
        '{"schema": 1, "league_id": "L", "user_id": "U", "their_roster_id": 3, '
        '"give": ["a"], "get": ["x"], "my_drops": [], "their_drops": [], '
        '"returns": {}, "start_week": 11}'
    )


def test_job_does_not_analyze_a_two_sided_search_as_an_offer() -> None:
    sources = FakeSources()

    code, result = _run(sources, {**FINDER, "their_roster_id": 3, "get": ["x"]})

    assert code == 0
    assert result["error"]["code"] == "invalid_request"
    assert sources.urls == []
