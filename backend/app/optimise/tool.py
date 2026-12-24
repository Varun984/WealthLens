"""Agent tool: target weights for the family's direct stocks, and how each method has done."""

from datetime import date
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.backtest.report import BacktestReport, out_of_sample
from app.config import get_settings
from app.core.models import Frozen, Portfolio, Source, ToolResult
from app.core.precomputed import precomputed
from app.market.cache import MarketCache
from app.market.cash import cash_returns
from app.market.regime import turbulent_probability
from app.optimise.mean_variance import mean_variance_targets
from app.optimise.rahrl import STOCK_CAP, build_features, ensemble_targets, rahrl_targets
from app.optimise.saved import load_policies
from app.optimise.universe import stock_universe

EQUAL = "Equal weights"


class OptimiseError(ValueError):
    pass


class Method(StrEnum):
    MEAN_VARIANCE = "mean_variance"
    RA_HRL = "ra_hrl"


NAMES = {Method.MEAN_VARIANCE: "Mean-variance", Method.RA_HRL: "RA-HRL"}


class TargetWeight(Frozen):
    isin: str
    name: str
    weight: float  # of the money now in direct stocks


class Target(Frozen):
    decided_on: date
    weights: list[TargetWeight]  # largest first
    cash: float


class Comparison(Frozen):
    """Everything here is out of sample, after costs, on the same stocks and dates."""

    backtest: BacktestReport  # the strategy is RA-HRL, averaged over every training seed
    seed_sharpes: list[float]  # each training seed on its own
    targets: dict[Method, Target]
    universe_size: int


class StockSleeve(Frozen):
    """The part of the portfolio the optimiser may change: shares held directly."""

    value: float
    share_of_portfolio: float
    current: list[TargetWeight]
    left_alone: list[str]  # stocks outside the universe


class OptimiseReport(Frozen):
    sleeve: StockSleeve
    comparison: Comparison


def _target(row: pd.Series, day: pd.Timestamp, by_symbol: dict[str, tuple[str, str]]) -> Target:
    held = row[row > 0].sort_values(ascending=False)
    return Target(
        decided_on=day.date(),
        weights=[
            TargetWeight(isin=by_symbol[str(s)][0], name=by_symbol[str(s)][1], weight=float(w))
            for s, w in held.items()
        ],
        cash=max(0.0, float(1 - held.sum())),
    )


def compare(cache: MarketCache, policies: Path) -> Comparison:
    prices = stock_universe(cache)
    cash = cash_returns(cache, pd.DatetimeIndex(prices.index))
    saved, agents = load_policies(policies)
    index = np.log(cache.prices(["^NSEI"])["^NSEI"]).diff().dropna()
    features = build_features(prices, turbulent_probability(index, saved.regime))

    learned = ensemble_targets(features, list(agents.values()))
    classic = mean_variance_targets(prices, cash, STOCK_CAP)
    # Every method starts on the same day, so none has a head start.
    start = max(learned.index[0], classic.index[0])
    learned, classic = learned.loc[start:], classic.loc[start:]
    equal = pd.DataFrame(1 / prices.shape[1], index=learned.index, columns=prices.columns)

    def sharpe(targets: pd.DataFrame) -> float:
        return out_of_sample(prices, targets, {}, cash).strategy.sharpe

    members = cache.nifty50_members()
    return Comparison(
        backtest=out_of_sample(
            prices, learned, {NAMES[Method.MEAN_VARIANCE]: classic, EQUAL: equal}, cash
        ),
        seed_sharpes=[sharpe(rahrl_targets(features, a).loc[start:]) for a in agents.values()],
        targets={
            Method.RA_HRL: _target(learned.iloc[-1], learned.index[-1], members),
            Method.MEAN_VARIANCE: _target(classic.iloc[-1], classic.index[-1], members),
        },
        universe_size=prices.shape[1],
    )


@lru_cache(maxsize=2)
def _compare_once(cache_dir: Path, policies: Path, version: str, trained: float) -> Comparison:
    """Takes seconds and depends only on files, so keep it until one of them changes."""
    return precomputed(
        get_settings().results_dir,
        "comparison",
        Comparison,
        lambda: compare(MarketCache(cache_dir), policies),
    )


def comparison_for(cache: MarketCache, policies: Path) -> Comparison:
    if not policies.is_file():
        load_policies(policies)  # raises an error that says how to make it
    return _compare_once(cache.root, policies, cache.version(), policies.stat().st_mtime)


def stock_sleeve(portfolio: Portfolio, universe: dict[str, str], stocks: set[str]) -> StockSleeve:
    """``universe`` maps each ISIN the optimiser covers to its name."""
    direct = [h for h in portfolio.holdings if h.isin in stocks]
    covered = [h for h in direct if h.isin in universe]
    value = float(sum(h.value for h in covered))
    if value == 0:
        raise OptimiseError("The portfolio holds no direct stocks that the optimiser covers")
    current: dict[str, float] = {}
    for h in covered:
        current[h.isin] = current.get(h.isin, 0.0) + float(h.value) / value
    return StockSleeve(
        value=value,
        share_of_portfolio=value / float(portfolio.total_value),
        current=[
            TargetWeight(isin=i, name=universe[i], weight=w)
            for i, w in sorted(current.items(), key=lambda kv: -kv[1])
        ],
        left_alone=sorted({h.name for h in direct if h.isin not in universe}),
    )


def optimise_tool(
    portfolio: Portfolio, cache: MarketCache, policies: Path
) -> ToolResult[OptimiseReport]:
    comparison = comparison_for(cache, policies)
    members = cache.nifty50_members()
    universe = dict(members[str(s)] for s in stock_universe(cache).columns)
    stocks = {isin for isin, i in cache.instruments().items() if i.kind == "stock"}
    sleeve = stock_sleeve(portfolio, universe, stocks)
    trained = load_policies(policies)[0].train_end
    return ToolResult[OptimiseReport](
        tool="optimise.report",
        data=OptimiseReport(sleeve=sleeve, comparison=comparison),
        sources=[
            *portfolio.sources,
            *(cache.source(s) for s in ("prices", "navs", "nifty50")),
            Source(
                id="ra_hrl_policies",
                ref="research/policies.json",
                as_of=date.fromisoformat(trained),
            ),
        ],
        warnings=[
            "Only direct stocks are optimised. Funds, gold, debt and cash stay as they are.",
            "Both methods choose from today's Nifty 50 members, which flatters past returns."
            " Compare them with equal weights, which has the same bias.",
            *(
                f"{name} is not covered by the optimiser and stays as it is"
                for name in sleeve.left_alone
            ),
        ],
    )
