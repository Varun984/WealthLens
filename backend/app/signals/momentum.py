"""12-1 momentum: own the stocks that rose most over the past year, skipping the last month."""

import pandas as pd

YEAR, MONTH = 252, 21


def momentum_scores(prices: pd.DataFrame) -> pd.DataFrame:
    """Return from 12 months ago to 1 month ago. NaN until a stock has a year of history."""
    filled = prices.ffill()
    return filled.shift(MONTH) / filled.shift(YEAR) - 1


def _month_ends(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.groupby(pd.DatetimeIndex(frame.index).to_period("M")).tail(1)


def momentum_targets(prices: pd.DataFrame, top: int) -> pd.DataFrame:
    """At each month end, equal weights in the ``top`` highest scores."""
    scores = _month_ends(momentum_scores(prices))
    scores = scores[scores.notna().sum(axis=1) >= top]
    return (scores.rank(axis=1, ascending=False, method="first") <= top).astype(float) / top


def equal_weight_targets(prices: pd.DataFrame) -> pd.DataFrame:
    """The benchmark: every stock momentum could have chosen, in equal weights."""
    eligible = _month_ends(momentum_scores(prices)).notna()
    eligible = eligible[eligible.any(axis=1)]
    return eligible.astype(float).div(eligible.sum(axis=1), axis=0)
