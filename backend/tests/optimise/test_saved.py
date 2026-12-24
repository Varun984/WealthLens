from pathlib import Path

import numpy as np
import pytest

from app.market.regime import RegimeModel
from app.optimise.network import Network
from app.optimise.rahrl import Agent
from app.optimise.saved import PolicyError, load_policies, save_policies

REGIME = RegimeModel(
    start=(1.0, 0.0),
    transition=((0.9, 0.1), (0.2, 0.8)),
    mean=(0.001, -0.001),
    variance=(1e-4, 4e-4),
)


def test_round_trip_keeps_every_number(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    manager = Network([(rng.normal(size=(1, 3)), rng.normal(size=1))], "tanh", "clip")
    worker = Network([(rng.normal(size=(2, 3)), rng.normal(size=2))], "relu", "tanh")
    path = tmp_path / "p.json"
    save_policies(path, "2020-01-01", REGIME, {7: Agent(manager, worker)})
    saved, agents = load_policies(path)
    x = np.array([0.1, -0.2, 0.3])
    assert saved.regime == REGIME
    assert saved.train_end == "2020-01-01"
    np.testing.assert_array_equal(agents[7].manager(x), manager(x))
    np.testing.assert_array_equal(agents[7].worker(x), worker(x))


def test_a_missing_file_says_how_to_make_it(tmp_path: Path) -> None:
    with pytest.raises(PolicyError, match="train"):
        load_policies(tmp_path / "none.json")
