"""The exported networks must act exactly like the Stable-Baselines3 models they came from.

From backend/: uv run --group research pytest ../research
"""

import numpy as np
from envs import ManagerEnv, WorkerEnv
from stable_baselines3 import PPO, TD3
from train import HIDDEN, export_manager, export_worker


class _Spaces:
    """Enough of a market to build the environments' spaces."""


def test_worker_export_matches() -> None:
    env = WorkerEnv(_Spaces())  # type: ignore[arg-type]
    model = TD3("MlpPolicy", env, policy_kwargs={"net_arch": HIDDEN}, seed=1, device="cpu")
    exported = export_worker(model)
    for x in np.random.default_rng(0).uniform(-3, 3, (50, *env.observation_space.shape)):
        np.testing.assert_allclose(exported(x), model.predict(x, deterministic=True)[0], atol=1e-5)


def test_manager_export_matches() -> None:
    env = ManagerEnv(_Spaces(), None)  # type: ignore[arg-type]
    model = PPO("MlpPolicy", env, policy_kwargs={"net_arch": HIDDEN}, seed=1, device="cpu")
    exported = export_manager(model)
    for x in np.random.default_rng(0).uniform(-5, 5, (50, *env.observation_space.shape)):
        np.testing.assert_allclose(exported(x), model.predict(x, deterministic=True)[0], atol=1e-5)
