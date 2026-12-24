"""The baseline: monthly maximum-Sharpe portfolios from two years of past returns."""

import numpy as np
import pandas as pd
from pypfopt import EfficientFrontier, expected_returns, risk_models
from pypfopt.exceptions import OptimizationError
from threadpoolctl import threadpool_limits

from app.backtest.metrics import TRADING_DAYS

WINDOW = 504


def _optimise(window: pd.DataFrame, risk_free: float, cap: float) -> dict[str, float]:
    mean = expected_returns.mean_historical_return(window, frequency=TRADING_DAYS)
    covariance = risk_models.CovarianceShrinkage(window, frequency=TRADING_DAYS).ledoit_wolf()

    def frontier() -> EfficientFrontier:
        return EfficientFrontier(mean, covariance, weight_bounds=(0, cap))

    try:
        # Raises ValueError when no stock is expected to beat cash.
        best = frontier()
        best.max_sharpe(risk_free_rate=risk_free)
    except (ValueError, OptimizationError):
        best = frontier()
        best.min_volatility()
    return dict(best.clean_weights(cutoff=1e-4))


def mean_variance_targets(prices: pd.DataFrame, cash: pd.Series, cap: float) -> pd.DataFrame:
    """Target weights at each month end, using only prices up to that day."""
    filled = prices.ffill().dropna()
    if len(filled) < WINDOW + 1:
        raise ValueError(f"Mean-variance needs {WINDOW + 1} days of history, got {len(filled)}")
    days = pd.Series(filled.index, index=filled.index)
    decisions = days.groupby(pd.DatetimeIndex(filled.index).to_period("M")).last()
    rows = {}
    for day in decisions:
        window = filled.loc[:day].iloc[-(WINDOW + 1) :]
        if len(window) <= WINDOW:
            continue
        year = cash.loc[:day].iloc[-TRADING_DAYS:]
        risk_free = float(np.prod(1 + year.to_numpy(dtype=float))) - 1
        # The matrices are small, so extra threads only wait on each other and slow this down.
        with threadpool_limits(limits=1):
            rows[day] = _optimise(window, risk_free, cap)
    targets = pd.DataFrame.from_dict(rows, orient="index", columns=list(prices.columns))
    # Rounding inside the solver can leave the sum a hair away from one.
    return targets.div(targets.sum(axis=1), axis=0)
