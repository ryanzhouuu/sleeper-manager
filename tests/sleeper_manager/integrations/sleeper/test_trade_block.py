"""Trade block rows are read strictly, since Sleeper can change them without notice."""

import pytest

from sleeper_manager.integrations.sleeper.trade_block import TradeBlockError, parse_trade_block


def test_reads_who_listed_each_player() -> None:
    rows = [
        {"player_id": "a", "settings": {"otb": 6, "otb_added_at": 1798422224337}},
        {"player_id": "b", "settings": {"otb": None}},
        {"player_id": "c", "settings": None},
        {"player_id": "d", "settings": {}},
    ]

    assert parse_trade_block(rows) == {"a": 6}


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        [1],
        [{"settings": {}}],
        [{"player_id": "a", "settings": []}],
        [{"player_id": "a", "settings": {"otb": "6"}}],
        [{"player_id": "a", "settings": {"otb": True}}],
    ],
)
def test_unexpected_shapes_are_refused(payload: object) -> None:
    with pytest.raises(TradeBlockError):
        parse_trade_block(payload)
