import numpy as np
import pandas as pd
import pytest

from app.backtest.engine import run_backtest

DAYS = pd.bdate_range("2026-01-01", periods=5)


def cash(rate: float = 0.0) -> pd.Series:
    return pd.Series(rate, index=DAYS)


def frame(**columns: list[float]) -> pd.DataFrame:
    return pd.DataFrame(columns, index=DAYS[: len(next(iter(columns.values())))], dtype=float)


def test_signal_trades_at_the_next_close_and_earns_from_the_day_after() -> None:
    prices = frame(a=[100, 200, 400, 440, 484])
    # Decided after the close on day 0, bought at the close on day 1: the doubling on days 1
    # is missed, and day 2 is the first return earned.
    result = run_backtest(prices, pd.DataFrame({"a": [1.0]}, index=DAYS[:1]), cash(), cost=0)
    assert result.returns.tolist() == pytest.approx([0, 0, 1.0, 0.1, 0.1])


def test_cost_is_charged_on_what_is_traded() -> None:
    prices = frame(a=[100.0] * 5)
    targets = pd.DataFrame({"a": [1.0, 0.5]}, index=[DAYS[0], DAYS[2]])
    result = run_backtest(prices, targets, cash(), cost=0.01)
    assert result.returns.tolist() == pytest.approx([0, -0.01, 0, -0.005, 0])
    assert result.turnover.tolist() == pytest.approx([0, 1.0, 0, 0.5, 0])


def test_weights_drift_between_trades() -> None:
    prices = frame(a=[100, 100, 200, 200, 400], b=[100, 100, 100, 100, 100])
    targets = pd.DataFrame({"a": [0.5], "b": [0.5]}, index=DAYS[:1])
    result = run_backtest(prices, targets, cash(), cost=0)
    # Day 2: half doubles, so +50% and weights drift to 2/3 and 1/3. Day 4: 2/3 doubles.
    assert result.returns.tolist() == pytest.approx([0, 0, 0.5, 0, 2 / 3])


def test_uninvested_money_earns_cash() -> None:
    prices = frame(a=[100.0] * 5)
    targets = pd.DataFrame({"a": [0.4]}, index=DAYS[:1])
    result = run_backtest(prices, targets, cash(0.001), cost=0)
    assert result.returns.iloc[-1] == pytest.approx(0.0006, rel=1e-3)


def test_a_missing_price_is_caught_up_later() -> None:
    prices = frame(a=[100, 100, np.nan, 121, 121])
    targets = pd.DataFrame({"a": [1.0]}, index=DAYS[:1])
    result = run_backtest(prices, targets, cash(), cost=0)
    assert result.returns.tolist() == pytest.approx([0, 0, 0, 0.21, 0])


def test_last_day_decision_does_not_trade() -> None:
    targets = pd.DataFrame({"a": [1.0]}, index=DAYS[-1:])
    assert run_backtest(frame(a=[1.0] * 5), targets, cash(), cost=0.01).turnover.sum() == 0


@pytest.mark.parametrize(
    ("weights", "message"),
    [({"a": [0.7], "b": [0.7]}, "more than 100%"), ({"a": [-0.1], "b": [0.1]}, "negative")],
)
def test_leverage_and_shorting_are_rejected(weights: dict[str, list[float]], message: str) -> None:
    prices = frame(a=[1.0] * 5, b=[1.0] * 5)
    with pytest.raises(ValueError, match=message):
        run_backtest(prices, pd.DataFrame(weights, index=DAYS[:1]), cash(), cost=0)


def test_buying_something_unlisted_is_rejected() -> None:
    prices = frame(a=[np.nan, np.nan, np.nan, 1, 1])
    with pytest.raises(ValueError, match="no price"):
        run_backtest(prices, pd.DataFrame({"a": [1.0]}, index=DAYS[:1]), cash(), cost=0)


def test_changing_future_prices_never_changes_past_returns() -> None:
    rng = np.random.default_rng(1)
    days = pd.bdate_range("2025-01-01", periods=60)
    prices = pd.DataFrame(100 * np.exp(rng.normal(0, 0.02, (60, 2)).cumsum(0)), days, ["a", "b"])
    targets = pd.DataFrame({"a": [0.3, 0.8], "b": [0.7, 0.1]}, index=[days[5], days[30]])
    changed = prices.copy()
    changed.iloc[41:] *= 3
    flat = pd.Series(0.0, index=days)
    before = run_backtest(prices, targets, flat, cost=0.002).returns
    after = run_backtest(changed, targets, flat, cost=0.002).returns
    pd.testing.assert_series_equal(before.iloc[:41], after.iloc[:41])
