"""One backtest engine for every signal and allocator.

Timing: a target dated D may use anything known at the close on D. It is traded at the close of
the next trading day, and earns its first return the day after that.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class BacktestRun:
    returns: pd.Series
    turnover: pd.Series  # one-way: 1.0 means the whole portfolio was replaced


def _check(targets: pd.DataFrame) -> None:
    if (targets < 0).any(axis=None):
        raise ValueError("A target weight is negative; short positions are not supported")
    if (targets.sum(axis=1) > 1 + 1e-9).any():
        raise ValueError("Target weights add up to more than 100%")


def run_backtest(
    prices: pd.DataFrame, targets: pd.DataFrame, cash: pd.Series, cost: float
) -> BacktestRun:
    """Simulate a long-only portfolio, letting weights drift between trades.

    ``targets`` has one row per decision; whatever it leaves unallocated earns ``cash``, a daily
    return. ``cost`` is charged on the value of every asset bought or sold. A missing price
    counts as no move that day, and the whole move is booked when the price returns.
    """
    _check(targets)
    days = prices.index
    filled = prices[targets.columns].ffill()
    asset_returns = filled.pct_change(fill_method=None).fillna(0).to_numpy(dtype=float)
    cash_returns = cash.reindex(days).fillna(0).to_numpy(dtype=float)
    listed = filled.notna().to_numpy()

    # Two decisions can fall before the same trading day; the later one wins.
    trade_on = days.searchsorted(targets.index, side="right")
    goals = dict(zip(trade_on.tolist(), targets.to_numpy(dtype=float), strict=True))

    weights = np.zeros(len(targets.columns))
    returns, turnover = np.zeros(len(days)), np.zeros(len(days))
    for t in range(len(days)):
        held_cash = 1 - weights.sum()
        growth = 1 + weights @ asset_returns[t] + held_cash * cash_returns[t]
        weights = weights * (1 + asset_returns[t]) / growth
        goal = goals.get(t)
        if goal is not None:
            if (goal > 0)[~listed[t]].any():
                raise ValueError(f"A target on {days[t].date()} buys an asset that has no price")
            change = np.abs(goal - weights)
            cash_change = abs(goal.sum() - weights.sum())
            turnover[t] = (change.sum() + cash_change) / 2
            growth *= 1 - cost * change.sum()
            weights = goal
        returns[t] = growth - 1
    return BacktestRun(pd.Series(returns, index=days), pd.Series(turnover, index=days))
