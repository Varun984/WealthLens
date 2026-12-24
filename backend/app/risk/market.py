"""Portfolio returns, and historical VaR and CVaR.

Conventions: returns are simple daily returns as fractions. VaR and CVaR are losses, reported as
positive numbers, with a one-day horizon.
"""

import numpy as np
import pandas as pd
from numpy.typing import NDArray


def aligned_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """Returns between consecutive days on which every asset has a price.

    Filling gaps instead would create false zero returns and understate risk.
    """
    return prices.dropna().pct_change().iloc[1:]


def portfolio_returns(returns: pd.DataFrame, weights: pd.Series) -> pd.Series:
    """Today's weights applied to every past day, i.e. a daily-rebalanced historical simulation."""
    if set(returns.columns) != set(weights.index):
        raise ValueError("Returns and weights must cover the same assets")
    if not np.isclose(weights.sum(), 1):
        raise ValueError(f"Weights must sum to 1, got {weights.sum()}")
    return returns[weights.index].dot(weights)


def value_at_risk(returns: NDArray[np.float64], level: float) -> float:
    """The daily loss exceeded on (1 - level) of past days."""
    return float(-np.quantile(returns, 1 - level))


def cvar(returns: NDArray[np.float64], level: float) -> float:
    """The average loss on the days at or beyond VaR."""
    return float(-returns[returns <= np.quantile(returns, 1 - level)].mean())
