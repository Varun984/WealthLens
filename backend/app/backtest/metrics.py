"""Performance statistics shared by the risk engine and the backtests."""

from datetime import date

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from app.core.models import Frozen

TRADING_DAYS = 252


class Drawdown(Frozen):
    depth: float
    peak: date
    trough: date


class Performance(Frozen):
    """Net of costs. Drawdown is a loss, shown as a positive number. Turnover is one-way."""

    cagr: float
    volatility: float
    sharpe: float
    max_drawdown: float
    annual_turnover: float


def annualised_volatility(returns: NDArray[np.float64]) -> float:
    return float(np.std(returns, ddof=1) * np.sqrt(TRADING_DAYS))


def max_drawdown(returns: pd.Series) -> Drawdown:
    """The largest fall from a previous high, counting the starting value as a high."""
    wealth = np.concatenate([[1.0], np.cumprod(1 + returns.to_numpy(dtype=float))])
    falls = 1 - wealth / np.maximum.accumulate(wealth)
    trough = int(falls.argmax())
    peak = int(wealth[: trough + 1].argmax())
    # Position 0 is the start, before the first return, so it shares the first date.
    dates = [returns.index[0], *returns.index]
    return Drawdown(
        depth=float(falls[trough]), peak=dates[peak].date(), trough=dates[trough].date()
    )


def performance(returns: pd.Series, cash: pd.Series, turnover: pd.Series) -> Performance:
    """``cash`` is the daily risk-free return, which the Sharpe ratio is measured against."""
    daily = returns.to_numpy(dtype=float)
    excess = daily - cash.reindex(returns.index).to_numpy(dtype=float)
    years = len(daily) / TRADING_DAYS
    spread = np.std(excess, ddof=1)
    return Performance(
        cagr=float(np.prod(1 + daily) ** (1 / years) - 1),
        volatility=annualised_volatility(daily),
        sharpe=float(excess.mean() / spread * np.sqrt(TRADING_DAYS)) if spread > 0 else 0.0,
        max_drawdown=max_drawdown(returns).depth,
        annual_turnover=float(turnover.sum() / years),
    )
