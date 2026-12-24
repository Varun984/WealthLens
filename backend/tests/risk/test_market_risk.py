import math

import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import annualised_volatility, max_drawdown
from app.risk.market import aligned_returns, cvar, portfolio_returns, value_at_risk


def test_volatility_by_hand() -> None:
    returns = np.array([0.01, -0.01, 0.01, -0.01])
    # Sample variance: 4 x 0.0001 / 3
    assert annualised_volatility(returns) == pytest.approx(math.sqrt(0.0004 / 3) * math.sqrt(252))


def test_var_and_cvar_by_hand() -> None:
    # Losses of 1% to 100%. The 5% quantile sits between -96% and -95%, at -95.05%.
    returns = -np.arange(1, 101) / 100
    assert value_at_risk(returns, 0.95) == pytest.approx(0.9505)
    assert cvar(returns, 0.95) == pytest.approx((0.96 + 0.97 + 0.98 + 0.99 + 1.0) / 5)


def test_losses_are_positive_and_cvar_is_at_least_var() -> None:
    returns = np.random.default_rng(0).normal(0.0005, 0.01, 2000)
    assert 0 < value_at_risk(returns, 0.95) <= cvar(returns, 0.95)
    # A normal distribution puts VaR 1.645 and CVaR 2.063 standard deviations below the mean.
    assert value_at_risk(returns, 0.95) == pytest.approx(0.01645 - 0.0005, rel=0.08)
    assert cvar(returns, 0.95) == pytest.approx(0.02063 - 0.0005, rel=0.08)


def test_max_drawdown_by_hand() -> None:
    days = pd.bdate_range("2026-01-01", periods=5)
    # 1.0, 1.10, 0.88, 0.968, 0.7744, 1.1616
    result = max_drawdown(pd.Series([0.10, -0.20, 0.10, -0.20, 0.50], index=days))
    assert result.depth == pytest.approx(1 - 0.7744 / 1.10)
    assert (result.peak, result.trough) == (days[0].date(), days[3].date())


def test_a_loss_on_the_first_day_counts_as_drawdown() -> None:
    days = pd.bdate_range("2026-01-01", periods=2)
    assert max_drawdown(pd.Series([-0.1, 0.0], index=days)).depth == pytest.approx(0.1)


def test_no_loss_means_no_drawdown() -> None:
    days = pd.bdate_range("2026-01-01", periods=3)
    assert max_drawdown(pd.Series([0.1, 0.0, 0.1], index=days)).depth == 0


def test_returns_use_only_days_when_everything_is_priced() -> None:
    days = pd.bdate_range("2026-01-01", periods=4)
    prices = pd.DataFrame({"a": [100, 110, np.nan, 121], "b": [50, 50, 60, 100]}, index=days)
    returns = aligned_returns(prices)
    assert returns["a"].tolist() == pytest.approx([0.1, 0.1])
    assert returns["b"].tolist() == pytest.approx([0.0, 1.0])


def test_portfolio_return_is_the_weighted_sum() -> None:
    returns = pd.DataFrame({"a": [0.1, 0.0], "b": [0.0, -0.1]})
    got = portfolio_returns(returns, pd.Series({"b": 0.25, "a": 0.75}))
    assert got.tolist() == pytest.approx([0.075, -0.025])


def test_weights_must_match_and_sum_to_one() -> None:
    returns = pd.DataFrame({"a": [0.1], "b": [0.0]})
    with pytest.raises(ValueError, match="sum to 1"):
        portfolio_returns(returns, pd.Series({"a": 0.5, "b": 0.4}))
    with pytest.raises(ValueError, match="same assets"):
        portfolio_returns(returns, pd.Series({"a": 1.0}))
