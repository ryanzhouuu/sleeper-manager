"""Futures hold one persistent draw per player so before and after can share them."""

from dataclasses import replace
from statistics import fmean, pstdev

import pytest

from sleeper_manager.trades.futures import draw_futures
from tests.sleeper_manager.trades.support import CERTAIN, WEEKS

NOISY = replace(CERTAIN, level_error_sd=8.0, absence_start=0.1, absence_end=0.5)


def test_same_seed_repeats_and_other_seeds_differ() -> None:
    first = draw_futures({"a": 40.0, "b": 20.0}, WEEKS, count=20, seed=1, settings=NOISY)

    assert draw_futures({"a": 40.0, "b": 20.0}, WEEKS, count=20, seed=1, settings=NOISY) == first
    assert draw_futures({"a": 40.0, "b": 20.0}, WEEKS, count=20, seed=2, settings=NOISY) != first


def test_a_player_keeps_his_draws_when_others_change() -> None:
    alone = draw_futures({"a": 40.0}, WEEKS, count=20, seed=1, settings=NOISY)
    together = draw_futures({"b": 20.0, "a": 40.0}, WEEKS, count=20, seed=1, settings=NOISY)

    assert [future.level_factor["a"] for future in alone] == [
        future.level_factor["a"] for future in together
    ]
    assert [future.absent_weeks["a"] for future in alone] == [
        future.absent_weeks["a"] for future in together
    ]


def test_draws_match_the_settings() -> None:
    futures = draw_futures({"a": 40.0}, WEEKS, count=4000, seed=3, settings=NOISY)
    factors = [future.level_factor["a"] for future in futures]
    first_week = fmean(WEEKS[0] in future.absent_weeks["a"] for future in futures)
    second_week = fmean(WEEKS[1] in future.absent_weeks["a"] for future in futures)

    assert fmean(factors) == pytest.approx(1.0, abs=0.01)
    assert pstdev(factors) == pytest.approx(0.2, abs=0.01)
    assert first_week == pytest.approx(0.1, abs=0.02)
    assert second_week == pytest.approx(0.1 * 0.5 + 0.9 * 0.1, abs=0.02)


def test_level_error_is_the_same_points_for_every_player() -> None:
    futures = draw_futures({"star": 50.0, "role": 25.0}, WEEKS, count=4000, seed=3, settings=NOISY)

    star, role = (
        level * pstdev(future.level_factor[player] for future in futures)
        for player, level in (("star", 50.0), ("role", 25.0))
    )

    assert star == pytest.approx(8.0, abs=0.4)
    assert role == pytest.approx(8.0, abs=0.4)


def test_certain_settings_leave_players_unchanged() -> None:
    (future,) = draw_futures({"a": 40.0}, WEEKS, count=1, seed=3, settings=CERTAIN)

    assert future.level_factor == {"a": 1.0}
    assert future.absent_weeks == {"a": frozenset()}
