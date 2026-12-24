"""Agent tools for the risk engine."""

from datetime import date

import pandas as pd

from app.backtest.metrics import Drawdown, annualised_volatility, max_drawdown
from app.core.models import AssetClass, Frozen, Portfolio, ToolResult
from app.market.cache import MarketCache
from app.risk.allocation import (
    Allocation,
    Concentration,
    SectorExposure,
    allocation,
    concentration,
    sector_exposure,
)
from app.risk.market import aligned_returns, cvar, portfolio_returns, value_at_risk
from app.risk.overlap import FundPair, fund_overlap

LEVEL = 0.95
# Below this share of net assets, a disclosure leaves enough out to change the answer.
FULL_DISCLOSURE = 0.95


class RiskError(ValueError):
    pass


class AllocationReport(Frozen):
    allocation: Allocation
    concentration: Concentration
    sectors: SectorExposure


class MarketRisk(Frozen):
    """Fractions of portfolio value; losses are positive; VaR and CVaR are one-day."""

    volatility: float
    confidence: float  # of the VaR and CVaR below
    var_95: float
    var_95_inr: float
    cvar_95: float
    cvar_95_inr: float
    drawdown: Drawdown
    start: date
    end: date
    observations: int


class OverlapReport(Frozen):
    pairs: list[FundPair]
    company_names: dict[str, str]


def _equity_funds(portfolio: Portfolio, cache: MarketCache) -> dict[str, str]:
    known = cache.instruments()
    return {
        h.isin: h.name
        for h in portfolio.holdings
        if h.asset_class is AssetClass.EQUITY and h.isin in known and known[h.isin].kind == "fund"
    }


def _coverage_warnings(funds: dict[str, str], cache: MarketCache) -> list[str]:
    disclosed = cache.fund_holdings()
    warnings = []
    for isin, name in funds.items():
        if isin not in disclosed:
            warnings.append(f"No portfolio disclosure is cached for {name}")
            continue
        covered = sum(disclosed[isin].weights.values())
        if covered < FULL_DISCLOSURE:
            warnings.append(
                f"{name}: {covered:.1%} of assets are named shares as of {disclosed[isin].as_of}."
                " The rest is cash, debt or small positions, so true overlap may be higher"
            )
    return warnings


def allocation_tool(portfolio: Portfolio, cache: MarketCache) -> ToolResult[AllocationReport]:
    disclosed = {isin: f.weights for isin, f in cache.fund_holdings().items()}
    report = AllocationReport(
        allocation=allocation(portfolio),
        concentration=concentration(portfolio),
        sectors=sector_exposure(portfolio, disclosed, cache.sectors()),
    )
    return ToolResult[AllocationReport](
        tool="risk.allocation",
        data=report,
        sources=[*portfolio.sources, cache.source("fund_holdings"), cache.source("sectors")],
        warnings=_coverage_warnings(_equity_funds(portfolio, cache), cache),
    )


def price_history(isins: list[str], cache: MarketCache) -> pd.DataFrame:
    """Dividend-adjusted prices for stocks and ETFs, and NAVs for funds, one column per ISIN."""
    known = cache.instruments()
    missing = [i for i in isins if i not in known]
    if missing:
        raise RiskError(f"No price history for {', '.join(missing)}")
    funds = [i for i in isins if known[i].kind == "fund"]
    symbols = {s: i for i in isins if (s := known[i].symbol)}
    frames = []
    if symbols:
        frames.append(cache.prices(list(symbols), "adj_close").rename(columns=symbols))
    if funds:
        frames.append(cache.navs(funds))
    return pd.concat(frames, axis=1, sort=True)


def market_risk_tool(portfolio: Portfolio, cache: MarketCache) -> ToolResult[MarketRisk]:
    values = pd.Series({h.isin: 0.0 for h in portfolio.holdings})
    for h in portfolio.holdings:
        values[h.isin] += float(h.value)
    total = float(portfolio.total_value)
    returns = portfolio_returns(
        aligned_returns(price_history(list(values.index), cache)), values / values.sum()
    )
    daily = returns.to_numpy(dtype=float)
    var, tail = value_at_risk(daily, LEVEL), cvar(daily, LEVEL)
    return ToolResult[MarketRisk](
        tool="risk.market",
        data=MarketRisk(
            volatility=annualised_volatility(daily),
            confidence=LEVEL,
            var_95=var,
            var_95_inr=round(var * total, 2),
            cvar_95=tail,
            cvar_95_inr=round(tail * total, 2),
            drawdown=max_drawdown(returns),
            start=returns.index[0].date(),
            end=returns.index[-1].date(),
            observations=len(returns),
        ),
        sources=[*portfolio.sources, cache.source("prices"), cache.source("navs")],
        warnings=["Applies today's weights to past returns; it is not the family's own history"],
    )


def overlap_tool(portfolio: Portfolio, cache: MarketCache) -> ToolResult[OverlapReport]:
    funds = _equity_funds(portfolio, cache)
    disclosed = cache.fund_holdings()
    pairs = fund_overlap({n: disclosed[i].weights for i, n in funds.items() if i in disclosed})
    names = {i: n for f in disclosed.values() for i, n in f.names.items()}
    used = {c.isin for p in pairs for c in p.largest_common}
    warnings = _coverage_warnings(funds, cache)
    if len({disclosed[i].as_of for i in funds if i in disclosed}) > 1:
        warnings.append("The funds disclosed their portfolios on different dates")
    return ToolResult[OverlapReport](
        tool="risk.overlap",
        data=OverlapReport(pairs=pairs, company_names={i: names[i] for i in sorted(used)}),
        sources=[*portfolio.sources, cache.source("fund_holdings")],
        warnings=warnings,
    )
