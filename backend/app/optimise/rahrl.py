"""RA-HRL: a risk-aware hierarchical reinforcement learning allocator.

Two trained policies share the work. Each quarter the manager (PPO) reads the market state,
including the hidden Markov regime, and sets a CVaR budget. Each month the worker (TD3) reads
the same state plus that budget, and chooses how far to tilt towards four stock characteristics.
The tilts become capped long-only weights, and a hard rule moves money to cash until the
portfolio's past-year CVaR is within the budget.

The training code in ``research/`` uses these same functions, so the policies see the same
inputs and the same rules in training, in the backtest and in the app.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.optimise.construction import Array, cap_weights, limit_cvar, softmax_weights
from app.optimise.network import Network

MONTH, QUARTER, YEAR = 21, 63, 252
WARMUP = YEAR + QUARTER + 1  # days before every input exists
CHARACTERISTICS = ("momentum", "last_month", "volatility", "near_high")
TILTS = len(CHARACTERISTICS)
MANAGER_INPUTS = 7
WORKER_INPUTS = MANAGER_INPUTS + TILTS + 1
STOCK_CAP = 0.10
TILT_SIZE = 0.5  # keeps even a full tilt close enough to equal weights to stay diversified
BUDGET_LOW, BUDGET_HIGH = 0.01, 0.03
QUARTER_ENDS = (3, 6, 9, 12)


@dataclass(frozen=True)
class Features:
    """Inputs known at each day's close. Row ``t`` uses nothing after day ``t``."""

    days: pd.DatetimeIndex
    symbols: list[str]
    returns: Array  # day x stock
    market: Array  # day x manager input
    payoffs: Array  # day x characteristic: how each tilt has paid over the past quarter
    characteristics: Array  # day x stock x characteristic, standardised across stocks


@dataclass(frozen=True)
class Agent:
    manager: Network
    worker: Network


def _standardise(frame: pd.DataFrame) -> pd.DataFrame:
    centred = frame.sub(frame.mean(axis=1), axis=0)
    return centred.div(frame.std(axis=1), axis=0).clip(-3, 3)


def build_features(prices: pd.DataFrame, turbulent: pd.Series) -> Features:
    """``turbulent`` is the filtered probability of the turbulent regime on each day."""
    filled = prices.ffill().dropna()
    returns = filled.pct_change(fill_method=None).fillna(0)
    raw = [
        filled.shift(MONTH) / filled.shift(YEAR) - 1,
        filled / filled.shift(MONTH) - 1,
        returns.rolling(YEAR).std(),
        filled / filled.rolling(YEAR).max(),
    ]
    standard = [_standardise(c) for c in raw]
    payoffs = pd.concat(
        [
            (c.shift(1) * returns).mean(axis=1, skipna=False).rolling(QUARTER).sum()
            for c in standard
        ],
        axis=1,
    )

    average = returns.mean(axis=1)
    level = (1 + average).cumprod()
    # Fixed scales that bring each input to roughly minus one to one.
    market = pd.concat(
        [
            turbulent.reindex(filled.index).ffill() * 2 - 1,
            (level / level.shift(MONTH) - 1) / 0.05,
            (level / level.shift(QUARTER) - 1) / 0.10,
            (level / level.shift(YEAR) - 1) / 0.20,
            average.rolling(MONTH).std() * np.sqrt(YEAR) / 0.20 - 1,
            average.rolling(YEAR).std() * np.sqrt(YEAR) / 0.20 - 1,
            (level / level.rolling(YEAR).max() - 1) / 0.10,
        ],
        axis=1,
    )
    return Features(
        days=pd.DatetimeIndex(filled.index),
        symbols=[str(c) for c in filled.columns],
        returns=returns.to_numpy(dtype=float),
        market=market.clip(-5, 5).to_numpy(dtype=float),
        payoffs=(payoffs / 0.05).clip(-5, 5).to_numpy(dtype=float),
        characteristics=np.stack([c.to_numpy(dtype=float) for c in standard], axis=2),
    )


def cvar_budget(action: float) -> float:
    """The manager's action in [-1, 1] as a limit on one-day 95% CVaR."""
    return BUDGET_LOW + (action + 1) / 2 * (BUDGET_HIGH - BUDGET_LOW)


def worker_input(features: Features, t: int, budget_action: float) -> Array:
    return np.concatenate([features.market[t], features.payoffs[t], [budget_action]])


def allocate(features: Features, t: int, budget_action: float, tilts: Array) -> Array:
    """Stock weights for a decision at the close of day ``t``. The remainder is cash."""
    weights = cap_weights(
        softmax_weights(TILT_SIZE * features.characteristics[t] @ tilts), STOCK_CAP
    )
    past = features.returns[t - YEAR + 1 : t + 1]
    return limit_cvar(weights, past, cvar_budget(budget_action))


def rahrl_targets(features: Features, agent: Agent) -> pd.DataFrame:
    """Monthly target weights, with the CVaR budget reset at each quarter end."""
    positions = pd.Series(range(len(features.days)), index=features.days).iloc[WARMUP:]
    decisions = positions.groupby(pd.DatetimeIndex(positions.index).to_period("M")).last()
    budget_action: float | None = None
    rows = []
    for t in decisions:
        if budget_action is None or features.days[t].month in QUARTER_ENDS:
            budget_action = float(agent.manager(features.market[t])[0])
        tilts = agent.worker(worker_input(features, t, budget_action))
        rows.append(allocate(features, t, budget_action, tilts))
    return pd.DataFrame(rows, index=features.days[decisions.to_numpy()], columns=features.symbols)


def ensemble_targets(features: Features, agents: Sequence[Agent]) -> pd.DataFrame:
    """Average the agents' weights. The stock cap still holds, and so does the average budget."""
    total = rahrl_targets(features, agents[0])
    for agent in agents[1:]:
        total = total + rahrl_targets(features, agent)
    return total / len(agents)
