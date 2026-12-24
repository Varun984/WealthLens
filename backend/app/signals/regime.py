"""A two-state hidden Markov model of calm and turbulent markets.

The model is fitted once, on training dates only. Each day's probability then comes from the
forward filter, which uses returns up to that day. hmmlearn's own ``predict`` and
``predict_proba`` smooth over the whole sample, so using them in a backtest would be look-ahead.
"""

import logging

import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM
from scipy.stats import norm

from app.core.models import Frozen

SEEDS = range(10)
type Pair = tuple[float, float]


class RegimeModel(Frozen):
    """State 0 is calm and state 1 is turbulent, meaning the higher variance."""

    start: Pair
    transition: tuple[Pair, Pair]
    mean: Pair
    variance: Pair


def fit_regimes(returns: pd.Series) -> RegimeModel:
    """Fit from several starting points and keep the most likely, since EM finds local optima."""
    x = returns.to_numpy(dtype=float).reshape(-1, 1)
    logging.getLogger("hmmlearn").setLevel(logging.ERROR)
    fits = [
        # The default variance prior of 0.01 is far larger than a daily return's variance.
        GaussianHMM(
            n_components=2, covariance_type="diag", covars_prior=1e-6, n_iter=500, random_state=seed
        ).fit(x)
        for seed in SEEDS
    ]
    best = max(fits, key=lambda m: m.score(x))
    variance = best.covars_.reshape(2, -1)[:, 0]
    order = np.argsort(variance)
    return RegimeModel(
        start=tuple(best.startprob_[order].tolist()),
        transition=tuple(tuple(row) for row in best.transmat_[np.ix_(order, order)].tolist()),
        mean=tuple(best.means_[order, 0].tolist()),
        variance=tuple(variance[order].tolist()),
    )


def turbulent_probability(returns: pd.Series, model: RegimeModel) -> pd.Series:
    """Probability of the turbulent state each day, given returns up to and including that day."""
    transition = np.array(model.transition)
    log_density = norm.logpdf(
        returns.to_numpy(dtype=float)[:, None], loc=model.mean, scale=np.sqrt(model.variance)
    )
    # Dividing by the larger density avoids underflow on extreme days.
    density = np.exp(log_density - log_density.max(axis=1, keepdims=True))
    belief = np.array(model.start)
    out = np.empty(len(returns))
    for t, likelihood in enumerate(density):
        prior = belief if t == 0 else belief @ transition
        belief = prior * likelihood
        belief /= belief.sum()
        out[t] = belief[1]
    return pd.Series(out, index=returns.index)


def regime_targets(probability: pd.Series, symbol: str) -> pd.DataFrame:
    """Hold the index when calm and cash when turbulent, trading only when the regime changes."""
    weight = (probability < 0.5).astype(float)
    return weight[weight.ne(weight.shift())].to_frame(symbol)
