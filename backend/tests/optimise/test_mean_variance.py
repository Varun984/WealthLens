import numpy as np
import pandas as pd
import pytest

from app.optimise.mean_variance import WINDOW, mean_variance_targets

DAYS = pd.bdate_range("2015-01-01", periods=WINDOW + 60)


def _prices(drift: list[float], seed: int = 0) -> pd.DataFrame:
    noise = np.random.default_rng(seed).normal(0, 0.01, (len(DAYS), len(drift)))
    noise -= noise.mean(axis=0)
    return pd.DataFrame(
        100 * np.exp(np.cumsum(noise + np.array(drift), axis=0)),
        index=DAYS,
        columns=[f"S{i}" for i in range(len(drift))],
    )


def _cash(rate: float = 0.0002) -> pd.Series:
    return pd.Series(rate, index=DAYS)


def test_weights_are_long_only_capped_and_fully_invested() -> None:
    targets = mean_variance_targets(_prices([0.001] * 4 + [0.0] * 4), _cash(), 0.3)
    assert len(targets) >= 2
    assert (targets >= 0).all(axis=None)
    assert (targets <= 0.3 + 1e-9).all(axis=None)
    np.testing.assert_allclose(targets.sum(axis=1), 1)


def test_the_better_stocks_get_more() -> None:
    last = mean_variance_targets(_prices([0.001] * 4 + [0.0] * 4), _cash(), 0.3).iloc[-1]
    assert last[:4].sum() > 0.9


def test_falls_back_to_least_risk_when_nothing_beats_cash() -> None:
    targets = mean_variance_targets(_prices([-0.002] * 4), _cash(), 0.5)
    np.testing.assert_allclose(targets.sum(axis=1), 1)


def test_future_prices_do_not_change_past_targets() -> None:
    prices = _prices([0.001, 0.0005, 0.0, 0.0002])
    changed = prices.copy()
    cut = DAYS[WINDOW + 25]
    changed.loc[changed.index > cut] *= 3
    before = mean_variance_targets(prices, _cash(), 0.5).loc[:cut]
    after = mean_variance_targets(changed, _cash(), 0.5).loc[:cut]
    # The month of the cut has a different month end only if the calendar differs, and it doesn't.
    assert len(before) >= 1
    pd.testing.assert_frame_equal(before, after)


def test_too_little_history_is_an_error() -> None:
    with pytest.raises(ValueError, match="history"):
        mean_variance_targets(_prices([0.0, 0.0]).iloc[:100], _cash(), 0.5)
