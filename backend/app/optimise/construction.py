"""Turn scores into a long-only portfolio within a stock cap and a CVaR budget."""

import numpy as np
from numpy.typing import NDArray

type Array = NDArray[np.float64]

TAIL = 0.05


def softmax_weights(scores: Array) -> Array:
    raised = np.exp(scores - scores.max())
    weights: Array = raised / raised.sum()
    return weights


def cap_weights(weights: Array, cap: float) -> Array:
    """Limit every weight to ``cap``, sharing the excess among the rest in proportion."""
    if cap * len(weights) < 1:
        raise ValueError(
            f"A cap of {cap:.0%} cannot hold a full portfolio of {len(weights)} stocks"
        )
    out = weights.copy()
    capped = np.zeros(len(out), dtype=bool)
    while (over := ~capped & (out > cap)).any():
        capped |= over
        out[capped] = cap
        free = ~capped
        if free.any():
            out[free] = weights[free] / weights[free].sum() * (1 - cap * capped.sum())
    return out


def historical_cvar(returns: Array) -> float:
    """Average loss over the worst 5% of days, as a positive number."""
    worst = max(1, int(np.ceil(TAIL * len(returns))))
    return float(-np.partition(returns, worst - 1)[:worst].mean())


def limit_cvar(weights: Array, returns: Array, budget: float) -> Array:
    """Scale into cash until the CVaR of these weights over past ``returns`` is in budget."""
    cvar = historical_cvar(returns @ weights)
    return weights if cvar <= budget else weights * (budget / cvar)
