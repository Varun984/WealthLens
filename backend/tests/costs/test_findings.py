import pandas as pd
import pytest

from app.costs.findings import commission_rate, duplicated_value

DAYS = pd.to_datetime(["2025-12-20", "2025-12-23", "2026-12-22"])
TODAY = pd.Timestamp("2026-12-22")


def test_commission_is_the_gap_between_the_two_plans() -> None:
    regular = pd.Series([100.0, 101.0, 110.0], index=DAYS)
    direct = pd.Series([200.0, 202.0, 222.2], index=DAYS)
    # From 20 December 2025, the last price a full year back: 11.1% against 10%.
    assert commission_rate(regular, direct, TODAY) == pytest.approx(1.111 / 1.10 - 1)


def test_less_than_a_year_is_refused() -> None:
    short = pd.Series([1.0, 1.1], index=DAYS[1:])
    with pytest.raises(ValueError, match="a year of NAVs"):
        commission_rate(short, short, TODAY)


def test_duplicated_rupees_take_the_smaller_amount_of_each_share() -> None:
    a, b = {"X": 0.10, "Y": 0.20}, {"X": 0.30, "Z": 0.70}
    # X is 100 through the first fund and 60 through the second.
    assert duplicated_value(a, 1000, b, 200) == pytest.approx(60)
