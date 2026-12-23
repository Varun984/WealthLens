import pandas as pd

from app.market.clean import find_bad_ticks


def series(*values: float) -> pd.Series:
    return pd.Series(list(values), index=pd.bdate_range("2026-01-01", periods=len(values)))


def test_one_and_two_day_spikes_that_revert_are_bad() -> None:
    assert find_bad_ticks(series(100, 101, 1.0, 100, 99)).tolist() == [
        False, False, True, False, False,
    ]  # fmt: skip
    assert find_bad_ticks(series(100, 1.0, 1.0, 101)).tolist() == [False, True, True, False]


def test_a_real_crash_and_rebound_is_kept() -> None:
    # Infosys, 20 to 24 March 2020
    assert not find_bad_ticks(series(585.7, 526.45, 590.0)).any()


def test_a_real_crash_that_does_not_revert_is_kept() -> None:
    assert not find_bad_ticks(series(100, 100, 79, 80, 78)).any()


def test_ordinary_moves_and_the_last_point_are_kept() -> None:
    assert not find_bad_ticks(series(100, 95, 100, 96, 40)).any()
