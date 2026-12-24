"""Train RA-HRL on dates before a cut-off and save the policies.

From backend/:
    uv run --group research python ../research/train.py            # final: data before 2020
    uv run --group research python ../research/train.py --check    # 2017-2019 held out

The settings below were fixed before any test result was seen. ``--check`` trains on data before
2017 and scores 2017 to 2019, so problems can be found without touching the test period.
"""

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# One process per seed already fills the machine; more threads in each only slow it down.
for library in ("OMP", "OPENBLAS", "MKL"):
    os.environ[f"{library}_NUM_THREADS"] = "1"

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import torch  # noqa: E402
from stable_baselines3 import PPO, TD3  # noqa: E402
from stable_baselines3.common.noise import NormalActionNoise  # noqa: E402

from app.backtest.config import COST, TEST_START  # noqa: E402
from app.backtest.engine import run_backtest  # noqa: E402
from app.backtest.metrics import performance  # noqa: E402
from app.market.cache import MarketCache  # noqa: E402
from app.market.cash import cash_returns  # noqa: E402
from app.market.regime import fit_regimes, turbulent_probability  # noqa: E402
from app.optimise.network import Network  # noqa: E402
from app.optimise.rahrl import (  # noqa: E402
    STOCK_CAP,
    TILTS,
    Agent,
    build_features,
    ensemble_targets,
    rahrl_targets,
)
from app.optimise.saved import save_policies  # noqa: E402
from app.optimise.universe import stock_universe  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from envs import ManagerEnv, Market, WorkerEnv  # noqa: E402

SEEDS = (0, 1, 2, 3, 4)
WORKER_STEPS, MANAGER_STEPS = 15_000, 20_000
HIDDEN = [32, 32]
DISCOUNT = 0.9
CHECK_START = pd.Timestamp("2017-01-01")
POLICIES = ROOT / "research" / "policies.json"


def _layers(module: torch.nn.Sequential) -> list[tuple[np.ndarray, np.ndarray]]:
    return [
        (m.weight.detach().numpy().astype(float), m.bias.detach().numpy().astype(float))
        for m in module
        if isinstance(m, torch.nn.Linear)
    ]


def export_worker(model: TD3) -> Network:
    return Network(_layers(model.actor.mu), "relu", "tanh")


def export_manager(model: PPO) -> Network:
    last = torch.nn.Sequential(model.policy.action_net)
    return Network(_layers(model.policy.mlp_extractor.policy_net) + _layers(last), "tanh", "clip")


def train_agent(market: Market, seed: int) -> Agent:
    torch.set_num_threads(1)
    worker = TD3(
        "MlpPolicy",
        WorkerEnv(market),
        gamma=DISCOUNT,
        learning_starts=1_000,
        batch_size=256,
        action_noise=NormalActionNoise(np.zeros(TILTS), np.full(TILTS, 0.2)),
        policy_kwargs={"net_arch": HIDDEN},
        seed=seed,
        device="cpu",
    ).learn(WORKER_STEPS)
    skill = export_worker(worker)
    manager = PPO(
        "MlpPolicy",
        ManagerEnv(market, skill),
        gamma=DISCOUNT,
        n_steps=1_000,
        batch_size=100,
        policy_kwargs={"net_arch": HIDDEN},
        seed=seed,
        device="cpu",
    ).learn(MANAGER_STEPS)
    return Agent(manager=export_manager(manager), worker=skill)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="hold out 2017 to 2019")
    check = parser.parse_args().check
    end = CHECK_START if check else TEST_START

    # Rows from the cut-off on are removed here, so training cannot reach them. The check then
    # sees 2017 to 2019 and nothing later.
    cache = MarketCache(ROOT / "data" / "cache")
    prices = stock_universe(cache).loc[: TEST_START - pd.Timedelta(days=1)]
    cash = cash_returns(cache, pd.DatetimeIndex(prices.index))
    index = np.log(cache.prices(["^NSEI"])["^NSEI"]).diff().dropna().loc[: prices.index[-1]]
    regime = fit_regimes(index[index.index < end])
    train_prices = prices[prices.index < end]
    features = build_features(train_prices, turbulent_probability(index[index.index < end], regime))
    market = Market(features, cash.reindex(features.days).to_numpy(dtype=float), len(features.days))
    print(f"Training on {features.days[0].date()} to {features.days[-1].date()}", flush=True)
    with ProcessPoolExecutor(len(SEEDS)) as pool:
        agents = dict(zip(SEEDS, pool.map(train_agent, [market] * len(SEEDS), SEEDS), strict=True))

    if not check:
        save_policies(POLICIES, str(end.date()), regime, agents)
        print(f"Saved {POLICIES.name}")
        return

    everything = build_features(prices, turbulent_probability(index, regime))
    candidates = {f"seed {s}": rahrl_targets(everything, a) for s, a in agents.items()}
    candidates["all seeds"] = ensemble_targets(everything, list(agents.values()))
    equal = candidates["all seeds"] * 0 + 1 / prices.shape[1]
    candidates["equal weights"] = equal
    for name, targets in candidates.items():
        assert (targets <= STOCK_CAP + 1e-9).all(axis=None)
        run = run_backtest(prices, targets, cash, COST)
        held_out = run.returns.index >= end
        result = performance(run.returns[held_out], cash, run.turnover[held_out])
        invested = targets.loc[end:].sum(axis=1).mean()
        print(name, {k: round(v, 3) for k, v in result.model_dump().items()}, f"{invested:.2f}")


if __name__ == "__main__":
    main()
