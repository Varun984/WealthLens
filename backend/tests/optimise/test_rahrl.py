import numpy as np
import pandas as pd
import pytest

from app.optimise.network import Network
from app.optimise.rahrl import (
    MANAGER_INPUTS,
    TILTS,
    WARMUP,
    WORKER_INPUTS,
    Agent,
    build_features,
    cvar_budget,
    ensemble_targets,
    rahrl_targets,
)

DAYS = pd.bdate_range("2015-01-01", periods=WARMUP + 130)


def _prices(n: int = 12) -> pd.DataFrame:
    steps = np.random.default_rng(1).normal(0.0004, 0.015, (len(DAYS), n))
    columns = [f"S{i}" for i in range(n)]
    return pd.DataFrame(100 * np.exp(steps.cumsum(axis=0)), index=DAYS, columns=columns)


def _turbulent() -> pd.Series:
    return pd.Series(np.random.default_rng(2).uniform(size=len(DAYS)), index=DAYS)


def _agent(seed: int = 0) -> Agent:
    rng = np.random.default_rng(seed)
    return Agent(
        manager=Network([(rng.normal(size=(1, MANAGER_INPUTS)), np.zeros(1))], "tanh", "clip"),
        worker=Network(
            [(rng.normal(size=(TILTS, WORKER_INPUTS)), np.zeros(TILTS))], "relu", "tanh"
        ),
    )


def test_network_matches_a_hand_calculation() -> None:
    layers = [
        (np.array([[1.0, -1.0], [0.0, 2.0]]), np.array([0.0, 1.0])),
        (np.array([[1.0, 1.0]]), np.array([-0.5])),
    ]
    x = np.array([1.0, 3.0])  # hidden: [-2, 7]; relu gives [0, 7]; output 6.5
    assert Network(layers, "relu", "clip")(x) == pytest.approx([1.0])
    assert Network(layers, "relu", "tanh")(x) == pytest.approx([np.tanh(6.5)])


def test_budget_runs_from_one_to_three_percent() -> None:
    assert [cvar_budget(a) for a in (-1.0, 0.0, 1.0)] == pytest.approx([0.01, 0.02, 0.03])


def test_targets_are_valid_portfolios() -> None:
    targets = rahrl_targets(build_features(_prices(), _turbulent()), _agent())
    assert len(targets) >= 5
    assert (targets >= 0).all(axis=None)
    assert (targets <= 0.1 + 1e-9).all(axis=None)
    assert (targets.sum(axis=1) <= 1 + 1e-9).all()


def test_future_data_does_not_change_past_targets() -> None:
    prices, turbulent = _prices(), _turbulent()
    cut = DAYS[WARMUP + 70]
    later = cut < DAYS
    changed = prices.copy()
    changed.loc[later] *= np.linspace(1, 3, later.sum())[:, None]
    other = turbulent.where(~later, 1.0)
    before = rahrl_targets(build_features(prices, turbulent), _agent()).loc[:cut]
    after = rahrl_targets(build_features(changed, other), _agent()).loc[:cut]
    assert len(before) >= 2
    pd.testing.assert_frame_equal(before, after)


def test_ensemble_averages_the_agents() -> None:
    features = build_features(_prices(), _turbulent())
    one, two = _agent(1), _agent(2)
    expected = (rahrl_targets(features, one) + rahrl_targets(features, two)) / 2
    pd.testing.assert_frame_equal(ensemble_targets(features, [one, two]), expected)
