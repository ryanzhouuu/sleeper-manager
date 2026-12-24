"""Validation weeks must never influence fitted prices or rating weights."""

from sleeper_manager.backtesting.trade_value import WEIGHTS, Price
from sleeper_manager.backtesting.trade_value_replay import Case, Window
from sleeper_manager.backtesting.trade_value_tuning import league_fit, league_grid


def _window(actual: float) -> Window:
    """The raw and lineup formulas prefer opposite players in this tiny league."""
    a = Case("a", actual, {"current": 0.0, "marginal": 10.0}, (90, 50, 0, 0, 0, 50), Price(10, 70))
    b = Case(
        "b",
        10 - actual,
        {"current": 10.0, "marginal": 0.0},
        (0, 50, 100, 100, 100, 50),
        Price(0, 30),
    )
    return Window("f", 2, [a, b], [(actual - 5, -5, 5)])


def test_fit_excludes_overlapping_windows_and_future_scores() -> None:
    early, late = _window(8), _window(0)
    train = [(2, 1, early), (2, 4, early)]
    check = [(6, 1, late), (6, 4, late)]
    fitted = league_fit([*train, (3, 4, late), *check], 6)
    assert fitted == league_fit([*train, *check], 6)
    assert fitted["lineup_percent"] == 80
    changed = league_fit([*train, (6, 1, early), (6, 4, early)], 6)
    assert changed["lineup_percent"] == fitted["lineup_percent"]
    assert changed["weights"] == fitted["weights"]
    assert changed["check_4w"] != fitted["check_4w"]


def test_regular_season_search_preserves_playoff_prior() -> None:
    assert WEIGHTS in league_grid()
    for w in league_grid():
        assert sum(w) == 100 and w[1] > w[-1] == WEIGHTS[-1]
