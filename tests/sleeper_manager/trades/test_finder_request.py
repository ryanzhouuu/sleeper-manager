"""A finder search is read strictly and can never be mistaken for an offer."""

import json

import pytest

from sleeper_manager.trades.finder_request import FinderRequest, parse_finder_request
from sleeper_manager.trades.models import TradeRefusal, parse_trade_request, trade_payload
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request


def _parse(**changes: object) -> FinderRequest:
    parsed = parse_trade_request({**FINDER, **changes})
    assert isinstance(parsed, FinderRequest)
    return parsed


def test_search_round_trips_through_the_job_format() -> None:
    assert trade_payload(parse_trade_request(FINDER)) == FINDER


def test_favoring_recent_games_is_optional_and_part_of_the_search() -> None:
    older = {key: value for key, value in FINDER.items() if key != "favor_recent"}

    assert parse_trade_request(older) == _parse()
    assert _parse(favor_recent=True) != _parse()
    assert trade_payload(_parse(favor_recent=True)) == {**FINDER, "favor_recent": True}


def test_older_searches_have_nobody_off_limits() -> None:
    older = {key: value for key, value in FINDER.items() if key != "off_limits"}

    assert parse_finder_request(older).off_limits == ()


def test_older_searches_are_not_limited_to_the_trade_block() -> None:
    older = {key: value for key, value in FINDER.items() if key != "on_block"}

    assert parse_finder_request(older).on_block is None


def test_trade_block_players_are_kept_even_when_nobody_or_a_target_is_listed() -> None:
    target = {"their_roster_id": 3, "get": ["x"], "on_block": ["y", "x"]}

    assert _parse(**target).on_block == ("x", "y")
    assert trade_payload(_parse(**target))["on_block"] == ["x", "y"]
    assert _parse(on_block=[]).on_block == ()
    assert trade_payload(_parse(on_block=[]))["on_block"] == []


def test_both_teams_untouchables_are_sorted_and_combined() -> None:
    search = _parse(protected=["d", "c"], off_limits=["y", "x"])

    assert search.off_limits == ("x", "y")
    assert search.untouchable == {"c", "d", "x", "y"}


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
        {"off_limits": "x"},
        {"on_block": "x"},
        {"on_block": [1]},
        {"off_limits": ["a"]},
        {"off_limits": ["b"]},
        {"their_roster_id": 3, "get": ["x"], "off_limits": ["x"]},
        {"their_roster_id": 6},
        {"their_roster_id": "3"},
        {"their_roster_id": 0},
        {"my_roster_id": True},
        {"my_roster_id": -1},
        {"expand_give": "false"},
        {"expand_get": None},
        {"favor_recent": "true"},
        {"favor_recent": None},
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
