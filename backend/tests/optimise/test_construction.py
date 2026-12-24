import numpy as np
import pytest

from app.optimise.construction import cap_weights, historical_cvar, limit_cvar, softmax_weights


def test_cap_moves_the_excess_to_the_others_in_proportion() -> None:
    capped = cap_weights(np.array([0.6, 0.3, 0.1]), 0.5)
    np.testing.assert_allclose(capped, [0.5, 0.375, 0.125])


def test_cap_holds_when_moving_the_excess_pushes_another_stock_over() -> None:
    capped = cap_weights(np.array([0.70, 0.28, 0.01, 0.01]), 0.4)
    np.testing.assert_allclose(capped, [0.4, 0.4, 0.1, 0.1])


def test_an_impossible_cap_is_rejected() -> None:
    with pytest.raises(ValueError, match="cap"):
        cap_weights(np.array([0.5, 0.5]), 0.4)


def test_cvar_averages_the_worst_five_percent() -> None:
    returns = np.full(40, 0.01)
    returns[[3, 17]] = [-0.04, -0.02]
    assert historical_cvar(returns) == pytest.approx(0.03)


def test_cvar_limit_moves_weight_into_cash() -> None:
    returns = np.full((40, 2), 0.01)
    returns[[3, 17]] = [[-0.04, -0.04], [-0.02, -0.02]]
    weights = np.array([0.5, 0.5])
    np.testing.assert_allclose(limit_cvar(weights, returns, 0.015), [0.25, 0.25])
    np.testing.assert_allclose(limit_cvar(weights, returns, 0.05), weights)


def test_softmax_prefers_high_scores_and_survives_large_ones() -> None:
    weights = softmax_weights(np.array([1000.0, 1000.0, 0.0]))
    np.testing.assert_allclose(weights, [0.5, 0.5, 0.0])
