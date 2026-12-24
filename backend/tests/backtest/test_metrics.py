import numpy as np
import pandas as pd
import pytest

from app.backtest.metrics import performance


def test_performance_by_hand() -> None:
    days = pd.bdate_range("2025-01-01", periods=252)
    returns = pd.Series(np.tile([0.01, -0.005], 126), index=days)
    turnover = pd.Series(0.0, index=days)
    turnover.iloc[[10, 200]] = 0.5
    result = performance(returns, pd.Series(0.0005, index=days), turnover)
    assert result.cagr == pytest.approx((1.01 * 0.995) ** 126 - 1)
    std = 0.0075 * np.sqrt(252 / 251)
    assert result.volatility == pytest.approx(std * np.sqrt(252))
    assert result.sharpe == pytest.approx((0.0025 - 0.0005) / std * np.sqrt(252))
    assert result.max_drawdown == pytest.approx(0.005)
    assert result.annual_turnover == pytest.approx(1.0)
