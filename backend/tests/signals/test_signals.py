import numpy as np
import pandas as pd
import pytest
from hmmlearn.hmm import GaussianHMM

from app.market.regime import RegimeModel, fit_regimes, turbulent_probability
from app.signals.momentum import equal_weight_targets, momentum_scores, momentum_targets
from app.signals.regime import regime_targets
from app.signals.valuation import SPLICE_DATE, pe_percentile, splice_pe, valuation_targets


@pytest.fixture
def prices() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    days = pd.bdate_range("2023-01-02", periods=700)
    steps = rng.normal(0.0004, 0.015, (700, 15))
    return pd.DataFrame(100 * np.exp(steps.cumsum(0)), days, [f"S{i}" for i in range(15)])


# Momentum


def test_momentum_score_skips_the_latest_month() -> None:
    days = pd.bdate_range("2025-01-01", periods=253)
    price = pd.Series(100.0, index=days)
    price.iloc[231] = 150.0  # 21 days before the last day
    price.iloc[232:] = 10.0  # the recent crash must not count
    assert momentum_scores(price.to_frame("a")).iloc[-1, 0] == pytest.approx(0.5)


def test_momentum_holds_the_strongest_equally(prices: pd.DataFrame) -> None:
    targets = momentum_targets(prices, top=5)
    scores = momentum_scores(prices)
    last = targets.iloc[-1]
    held = set(last[last > 0].index)
    assert held == set(scores.loc[targets.index[-1]].nlargest(5).index)
    assert last[last > 0].tolist() == pytest.approx([0.2] * 5)


def test_momentum_ignores_recent_listings(prices: pd.DataFrame) -> None:
    prices.loc[prices.index[:600], "S0"] = np.nan
    assert (momentum_targets(prices, top=5)["S0"] == 0).all()
    assert (equal_weight_targets(prices)["S0"] == 0).all()


# Valuation band


def test_splice_puts_old_pe_on_the_new_basis() -> None:
    days = pd.to_datetime(["2021-02-26", "2021-03-30", "2021-03-31"])
    assert days[2] == SPLICE_DATE
    spliced = splice_pe(pd.Series([40.43, 40.43, 33.2], index=days))
    # Same earnings yield either side, apart from that day's 1.04% fall in the index.
    assert spliced.iloc[1] == pytest.approx(33.2 * 14845.1 / 14690.7, rel=1e-4)
    assert spliced.iloc[2] == 33.2


def test_percentile_and_bands() -> None:
    months = pd.date_range("2021-04-30", periods=40, freq="ME")
    pe = pd.Series(np.linspace(20, 30, 40), index=months)
    pe.iloc[-1] = 10.0
    ranks = pe_percentile(pe)
    assert ranks.iloc[:35].isna().all()  # needs three years of history
    assert ranks.iloc[-2] == pytest.approx(1.0)
    assert ranks.iloc[-1] == pytest.approx(1 / 40)
    targets = valuation_targets(pe, "N")
    assert targets["N"].iloc[-2] == 0.5  # expensive
    assert targets["N"].iloc[-1] == 1.0  # cheap


# Regime


MODEL = RegimeModel(
    start=(0.9, 0.1),
    transition=((0.98, 0.02), (0.05, 0.95)),
    mean=(0.0005, -0.001),
    variance=(0.00005, 0.0006),
)


def hmm(model: RegimeModel) -> GaussianHMM:
    reference = GaussianHMM(n_components=2, covariance_type="diag")
    reference.startprob_ = np.array(model.start)
    reference.transmat_ = np.array(model.transition)
    reference.means_ = np.array(model.mean).reshape(-1, 1)
    reference.covars_ = np.array(model.variance).reshape(-1, 1)
    return reference


def test_filter_matches_hmmlearn_on_every_prefix() -> None:
    """Filtered and smoothed probabilities agree only on the last day of a sample."""
    returns = pd.Series(np.random.default_rng(3).normal(0, 0.015, 60))
    ours = turbulent_probability(returns, MODEL)
    for n in (1, 2, 30, 60):
        smoothed = hmm(MODEL).predict_proba(returns.to_numpy()[:n].reshape(-1, 1))
        assert ours.iloc[n - 1] == pytest.approx(smoothed[-1, 1], abs=1e-9)


def test_fit_recovers_calm_and_turbulent_periods() -> None:
    rng = np.random.default_rng(5)
    parts = [rng.normal(0.0005, 0.007, 500), rng.normal(-0.001, 0.025, 200)] * 2
    returns = pd.Series(np.concatenate(parts))
    model = fit_regimes(returns)
    assert model.variance[0] < model.variance[1]
    assert np.sqrt(model.variance) == pytest.approx([0.007, 0.025], rel=0.15)
    probability = turbulent_probability(returns, model)
    assert probability.iloc[100:480].mean() < 0.1
    assert probability.iloc[520:690].mean() > 0.9


def test_regime_targets_only_change_when_the_regime_does() -> None:
    days = pd.bdate_range("2026-01-01", periods=5)
    probability = pd.Series([0.1, 0.2, 0.9, 0.8, 0.3], index=days)
    targets = regime_targets(probability, "N")
    assert targets["N"].tolist() == [1.0, 0.0, 1.0]
    assert list(targets.index) == [days[0], days[2], days[4]]


# Look-ahead: changing anything after a date must not change decisions made by that date.


def test_no_signal_sees_the_future(prices: pd.DataFrame) -> None:
    cut = prices.index[500]
    changed = prices.copy()
    changed.loc[changed.index > cut] *= np.random.default_rng(9).uniform(0.2, 5, (199, 15))
    for build in (lambda p: momentum_targets(p, top=5), equal_weight_targets):
        pd.testing.assert_frame_equal(build(prices).loc[:cut], build(changed).loc[:cut])

    pe, pe_changed = prices["S0"], changed["S0"]
    pd.testing.assert_series_equal(pe_percentile(pe).loc[:cut], pe_percentile(pe_changed).loc[:cut])

    returns, returns_changed = prices["S0"].pct_change(), changed["S0"].pct_change()
    pd.testing.assert_series_equal(
        turbulent_probability(returns.iloc[1:], MODEL).loc[:cut],
        turbulent_probability(returns_changed.iloc[1:], MODEL).loc[:cut],
    )
