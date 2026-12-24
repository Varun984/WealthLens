"""Training environments for the RA-HRL worker and manager.

Timing matches the backtest: decide at the close of day t, trade at the close of t + 1, and earn
the first return on t + 2. Every episode starts on a random training day, which gives far more
variety than fixed month ends.
"""

from dataclasses import dataclass
from typing import Any

import gymnasium as gym
import numpy as np

from app.backtest.config import COST
from app.optimise.construction import Array
from app.optimise.network import Network
from app.optimise.rahrl import (
    MANAGER_INPUTS,
    MONTH,
    TILTS,
    WARMUP,
    WORKER_INPUTS,
    Features,
    allocate,
    worker_input,
)

MONTHS_PER_QUARTER = 3
EPISODE_MONTHS = 24
RISK_AVERSION = 5.0


@dataclass(frozen=True)
class Period:
    log_return: float  # net of costs
    variance: float  # of daily returns, summed over the period
    daily: Array
    weights: Array  # after drifting


class Market:
    """Training data and the rules for moving a portfolio through one month of it."""

    def __init__(self, features: Features, cash: Array, train_days: int) -> None:
        self.features = features
        self.cash = cash
        self.last_start = train_days - 2 - MONTH  # the month held must end inside training

    def random_start(self, rng: np.random.Generator, months: int) -> int:
        return int(rng.integers(WARMUP, self.last_start - (months - 1) * MONTH + 1))

    def hold(self, t: int, weights: Array, previous: Array) -> Period:
        days = slice(t + 2, t + 2 + MONTH)
        growth = np.cumprod(1 + self.features.returns[days], axis=0)
        cash = np.cumprod(1 + self.cash[days])
        value = growth @ weights + (1 - weights.sum()) * cash
        daily = value / np.concatenate([[1.0], value[:-1]]) - 1
        cost = COST * np.abs(weights - previous).sum()
        return Period(
            log_return=float(np.log(value[-1]) + np.log1p(-cost)),
            variance=float((daily**2).sum()),
            daily=daily,
            weights=weights * growth[-1] / value[-1],
        )


class WorkerEnv(gym.Env[Array, Array]):
    """Choose tilts each month.

    Rewarded for beating equal weights at the same exposure, less a penalty for straying from
    them, so that a lucky concentrated bet is worth less than a steady edge.
    """

    def __init__(self, market: Market) -> None:
        self.market = market
        self.observation_space = gym.spaces.Box(-5, 5, (WORKER_INPUTS,), np.float64)
        self.action_space = gym.spaces.Box(-1, 1, (TILTS,), np.float32)

    def _observe(self) -> Array:
        if self.month % MONTHS_PER_QUARTER == 0:
            # The worker learns to serve any budget before the manager exists.
            self.budget = float(self.np_random.uniform(-1, 1))
        return worker_input(self.market.features, self.t, self.budget)

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[Array, dict[str, Any]]:
        super().reset(seed=seed)
        self.t = self.market.random_start(self.np_random, EPISODE_MONTHS)
        self.month = 0
        self.held = self.held_equal = np.zeros(len(self.market.features.symbols))
        return self._observe(), {}

    def step(self, action: Array) -> tuple[Array, float, bool, bool, dict[str, Any]]:
        weights = allocate(self.market.features, self.t, self.budget, np.asarray(action, float))
        equal = np.full(len(weights), weights.sum() / len(weights))
        mine = self.market.hold(self.t, weights, self.held)
        other = self.market.hold(self.t, equal, self.held_equal)
        self.held, self.held_equal = mine.weights, other.weights
        active_variance = float(((mine.daily - other.daily) ** 2).sum())
        excess = mine.log_return - other.log_return
        reward = 100 * (excess - RISK_AVERSION / 2 * active_variance)
        self.month += 1
        done = self.month == EPISODE_MONTHS
        if not done:
            self.t += MONTH
        return self._observe(), reward, False, done, {}


class ManagerEnv(gym.Env[Array, Array]):
    """Choose a CVaR budget each quarter. Rewarded for return less a penalty for variance."""

    def __init__(self, market: Market, worker: Network) -> None:
        self.market = market
        self.worker = worker
        self.observation_space = gym.spaces.Box(-5, 5, (MANAGER_INPUTS,), np.float64)
        self.action_space = gym.spaces.Box(-1, 1, (1,), np.float32)

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[Array, dict[str, Any]]:
        super().reset(seed=seed)
        self.t = self.market.random_start(self.np_random, EPISODE_MONTHS)
        self.month = 0
        self.held = np.zeros(len(self.market.features.symbols))
        return self.market.features.market[self.t], {}

    def step(self, action: Array) -> tuple[Array, float, bool, bool, dict[str, Any]]:
        features, budget = self.market.features, float(action[0])
        reward = 0.0
        for _ in range(MONTHS_PER_QUARTER):
            tilts = self.worker(worker_input(features, self.t, budget))
            period = self.market.hold(self.t, allocate(features, self.t, budget, tilts), self.held)
            self.held = period.weights
            reward += 10 * (period.log_return - RISK_AVERSION / 2 * period.variance)
            self.month += 1
            if self.month < EPISODE_MONTHS:
                self.t += MONTH
        return features.market[self.t], reward, False, self.month == EPISODE_MONTHS, {}
