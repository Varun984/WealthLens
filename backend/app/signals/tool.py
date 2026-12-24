"""Agent tool: current signal readings, each with its out-of-sample backtest."""

from datetime import date

import numpy as np
import pandas as pd

from app.backtest.config import TEST_START
from app.backtest.report import BacktestReport, out_of_sample
from app.core.models import Frozen, ToolResult
from app.market.cache import MarketCache
from app.signals.momentum import equal_weight_targets, momentum_scores, momentum_targets
from app.signals.regime import RegimeModel, fit_regimes, regime_targets, turbulent_probability
from app.signals.valuation import pe_percentile, splice_pe, valuation_targets

INDEX, INDEX_FUND = "^NSEI", "NIFTYBEES.NS"
CASH_FUND = "INF109K01Q49"  # a liquid fund stands in for the risk-free rate
TOP = 10
HELD = "Nifty 50 ETF, held"


class MomentumSignal(Frozen):
    as_of: date
    leaders: dict[str, float]
    backtest: BacktestReport


class ValuationSignal(Frozen):
    as_of: date
    pe: float
    percentile: float
    equity_weight: float
    backtest: BacktestReport


class RegimeSignal(Frozen):
    as_of: date
    regime: str
    turbulent_probability: float
    model: RegimeModel
    backtest: BacktestReport


class SignalsReport(Frozen):
    momentum: MomentumSignal
    valuation: ValuationSignal
    regime: RegimeSignal


def cash_returns(cache: MarketCache, days: pd.DatetimeIndex) -> pd.Series:
    nav = cache.navs([CASH_FUND])[CASH_FUND]
    on_days = nav.reindex(nav.index.union(days)).ffill().reindex(days)
    return on_days.pct_change(fill_method=None).fillna(0)


def _momentum(cache: MarketCache) -> MomentumSignal:
    prices = cache.prices(cache.nifty50(), "adj_close")
    latest = momentum_scores(prices).iloc[-1].nlargest(TOP)
    return MomentumSignal(
        as_of=prices.index[-1].date(),
        leaders={str(k).removesuffix(".NS"): float(v) for k, v in latest.items()},
        backtest=out_of_sample(
            prices,
            momentum_targets(prices, TOP),
            {"Same stocks, equal weights": equal_weight_targets(prices)},
            cash_returns(cache, pd.DatetimeIndex(prices.index)),
        ),
    )


def _held(prices: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({INDEX_FUND: [1.0]}, index=prices.index[:1])


def _valuation(cache: MarketCache, fund: pd.DataFrame, cash: pd.Series) -> ValuationSignal:
    published = cache.index_valuation()["pe"]
    pe = splice_pe(published)
    targets = valuation_targets(pe, INDEX_FUND)
    constant = pd.DataFrame({INDEX_FUND: 0.75}, index=targets.index)
    return ValuationSignal(
        as_of=published.index[-1].date(),
        pe=float(published.iloc[-1]),
        percentile=float(pe_percentile(pe).iloc[-1]),
        equity_weight=float(targets[INDEX_FUND].iloc[-1]),
        backtest=out_of_sample(
            fund, targets, {"Constant 75% equity": constant, HELD: _held(fund)}, cash
        ),
    )


def _regime(cache: MarketCache, fund: pd.DataFrame, cash: pd.Series) -> RegimeSignal:
    returns = np.log(cache.prices([INDEX])[INDEX]).diff().dropna()
    model = fit_regimes(returns[returns.index < TEST_START])
    probability = turbulent_probability(returns, model)
    latest = float(probability.iloc[-1])
    return RegimeSignal(
        as_of=returns.index[-1].date(),
        regime="turbulent" if latest >= 0.5 else "calm",
        turbulent_probability=latest,
        model=model,
        backtest=out_of_sample(
            fund, regime_targets(probability, INDEX_FUND), {HELD: _held(fund)}, cash
        ),
    )


def signals_tool(cache: MarketCache) -> ToolResult[SignalsReport]:
    fund = cache.prices([INDEX_FUND], "adj_close").dropna()
    cash = cash_returns(cache, pd.DatetimeIndex(fund.index))
    return ToolResult[SignalsReport](
        tool="signals.report",
        data=SignalsReport(
            momentum=_momentum(cache),
            valuation=_valuation(cache, fund, cash),
            regime=_regime(cache, fund, cash),
        ),
        sources=[cache.source(s) for s in ("prices", "navs", "nifty50", "index_valuation")],
        warnings=[
            "Momentum uses today's Nifty 50 members for past dates (survivorship bias), which"
            " flatters its returns. Compare it with its benchmark, which has the same bias.",
            "Signals describe past patterns. They are not advice to buy or sell.",
        ],
    )
