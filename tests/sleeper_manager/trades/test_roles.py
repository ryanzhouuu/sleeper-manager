"""Role estimates use observed minutes and only change on the expected return date."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.outlook import RECENT_SETTINGS, LevelSource, PlayerHistory
from sleeper_manager.trades.roles import Rotation, Teammate, adjust_role, rotations
from sleeper_manager.trades.weeks import player_week
from tests.sleeper_manager.trades.support import outlook

DAY = date(2026, 12, 1)
TEAMS = {"a": "den", "b": "den"}


def _rows(player: str, minutes: list[int]) -> tuple[GameRow, ...]:
    return tuple(
        GameRow(player, 1, DAY + timedelta(days=i), "den", value or None, value)
        for i, value in enumerate(minutes)
    )


def test_temporary_opportunity_expires_even_in_the_middle_of_a_week() -> None:
    own = _rows("a", [12] * 5 + [28] * 5)
    partner = _rows("b", [30] * 5 + [0] * 5)
    profile = rotations(reversed(own + partner))["a"]
    assert profile.average == 20
    assert profile.trend == 4
    assert profile.links == (Teammate("b", 16 * 5 / 11, 0.75),)
    back = DAY + timedelta(days=12)
    before = back - timedelta(days=1)
    base = outlook("a", 20)
    adjusted = adjust_role(base, PlayerHistory(own, 0), profile, TEAMS, {"b": back})
    assert adjusted.game_parameters(before)[0] > 20 > adjusted.game_parameters(back)[0]
    assert adjusted.game_parameters(back)[0] == adjusted.level
    high = player_week(adjusted, (before, before))
    low = player_week(adjusted, (back, back))
    assert high.mean > player_week(adjusted, (before, back)).mean > low.mean
    returning = replace(adjusted, returns_on=back)
    assert player_week(returning, (before, back)) == player_week(adjusted, (back,))


def test_sparse_history_missing_rows_and_a_departed_teammate_do_not_imply_absences() -> None:
    own = _rows("a", [10] * 5 + [30] * 5)
    assert rotations(own[:4]) == {}
    for partner in (_rows("b", [30] * 5), _rows("b", [30] * 9 + [0]), _rows("b", [0] * 10)):
        assert not rotations(own + partner)["a"].links
    profile = Rotation("den", 20, 0, (Teammate("b", 10, 0.5),))
    history = PlayerHistory(own, 0)
    base = outlook("a", 20)
    moved = adjust_role(base, history, profile, {"b": "bos"}, {"b": DAY})
    assert moved.level == 20 and not moved.temporary_levels
    assert adjust_role(base, history, replace(profile, team="bos"), TEAMS, {}) == base
    assert adjust_role(base, history, profile, TEAMS, {}, LevelSource.FORECAST) == base


def test_recent_minutes_move_both_ways_and_use_individual_scoring_rate() -> None:
    for sign in (-1, 1):
        own = _rows("a", [20 - 8 * sign] * 5 + [20 + 8 * sign] * 5)
        own = tuple(replace(row, points=row.minutes * 1.5) for row in own)
        result = adjust_role(
            outlook("a", 30), PlayerHistory(own, 0), rotations(own)["a"], TEAMS, {}
        )
        assert result.level == pytest.approx(30 + sign * 4)


def test_recent_minutes_are_not_counted_twice_when_the_level_favors_recent_games() -> None:
    own = _rows("a", [12] * 5 + [28] * 5)
    history, base = PlayerHistory(own, 0), outlook("a", 20)
    profile = Rotation("den", 20, 4, (Teammate("b", 10, 0.5),))

    alone = adjust_role(
        base, history, replace(profile, links=()), TEAMS, {}, settings=RECENT_SETTINGS
    )
    linked = adjust_role(base, history, profile, TEAMS, {}, settings=RECENT_SETTINGS)
    trending = adjust_role(base, history, profile, TEAMS, {})

    assert alone.level == base.level
    assert linked.level < min(base.level, trending.level)


def test_three_largest_effects_are_deterministic_and_joint_shift_is_capped() -> None:
    own = _rows("a", [10] * 10 + [30] * 10)
    rows = list(own)
    for other in "edcb":
        rows.extend(_rows(other, [30] * 10 + [0] * 10))
    profile = rotations(rows)["a"]
    assert [link.player for link in profile.links] == list("bcd")
    changed = adjust_role(
        outlook("a", 20),
        PlayerHistory(own, 0),
        profile,
        dict.fromkeys("abcd", "den"),
        {},
        LevelSource.SEASON,
    )
    assert changed.level == 10
