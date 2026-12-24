"""One rebalance from start to finish: target weights, orders, suitability check, audit entry."""

from decimal import Decimal
from pathlib import Path

from app.backtest.config import COST
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.compliance.rules import Exposure, Suitability, check_suitability
from app.core.models import AssetClass, Frozen, Holding, Portfolio, Source, ToolResult
from app.execution.orders import OrderPlan, plan_orders
from app.market.cache import MarketCache
from app.optimise.tool import NAMES, Method, Target, optimise_tool

EQUITY = {AssetClass.EQUITY, AssetClass.US_EQUITY}


class RebalanceProposal(Frozen):
    method: Method
    target: Target | None
    before: Exposure
    after: Exposure
    suitability: Suitability
    plan: OrderPlan | None  # None when the proposal is blocked
    audit_id: int


def _exposure(
    portfolio: Portfolio, stocks: list[tuple[str, Decimal]], other_equity: Decimal, total: Decimal
) -> Exposure:
    by_name: dict[str, Decimal] = {}
    for name, value in stocks:
        by_name[name] = by_name.get(name, Decimal(0)) + value
    equity = other_equity + sum(by_name.values(), Decimal(0))
    return Exposure(
        equity=float(equity / total), stocks={n: float(v / total) for n, v in by_name.items()}
    )


def rebalance_tool(
    portfolio: Portfolio,
    cache: MarketCache,
    policies: Path,
    log: AuditLog,
    method: Method,
    profile: Profile,
) -> ToolResult[RebalanceProposal]:
    """Orders are only returned when the resulting portfolio fits the profile."""
    optimised = optimise_tool(portfolio, cache, policies)
    target = optimised.data.comparison.targets[method]
    weights = {w.isin: w.weight for w in target.weights}
    tradable = {w.isin for w in optimised.data.sleeve.current}

    members = cache.nifty50_members()
    symbols = {isin: symbol for symbol, (isin, _) in members.items()}
    names = {isin: name for isin, name in members.values()}
    needed = sorted(tradable | set(weights))
    closes = cache.prices([symbols[i] for i in needed]).ffill().iloc[-1]
    prices = {i: Decimal(str(round(float(closes[symbols[i]]), 2))) for i in needed}

    held: list[Holding] = [h for h in portfolio.holdings if h.isin in tradable]
    plan = plan_orders(held, weights, prices, names, Decimal(str(COST)))

    known = cache.instruments()
    untouched = [
        h
        for h in portfolio.holdings
        if h.isin not in tradable and h.isin in known and known[h.isin].kind == "stock"
    ]
    fixed_stocks = [(h.name, h.value) for h in untouched]
    other_equity = sum(
        (
            h.value
            for h in portfolio.holdings
            if h.asset_class in EQUITY and h not in untouched and h.isin not in tradable
        ),
        Decimal(0),
    )
    total = portfolio.total_value
    before = _exposure(
        portfolio,
        [*fixed_stocks, *((names[h.isin], h.value) for h in held)],
        other_equity,
        total,
    )
    after = _exposure(
        portfolio,
        [*fixed_stocks, *((p.name, p.units * prices[p.isin]) for p in plan.positions)],
        other_equity,
        total - plan.estimated_cost,
    )
    suitability = check_suitability(after, profile)
    entry = log.append(
        portfolio.id,
        "rebalance_proposed" if suitability.suitable else "rebalance_blocked",
        {
            "method": method,
            "profile": profile,
            "decided_on": str(target.decided_on),
            "market_data": cache.version()[:12],
            "holdings": [
                {"owner": h.owner, "isin": h.isin, "units": str(h.units), "value": str(h.value)}
                for h in portfolio.holdings
            ],
            "reasons": [r.reason for r in suitability.rules],
            "orders": [o.model_dump(mode="json") for o in plan.orders],
        },
    )
    allowed = suitability.suitable
    return ToolResult[RebalanceProposal](
        tool="agent.rebalance",
        data=RebalanceProposal(
            method=method,
            # The targets would be a recommendation too, so they are held back when blocked.
            target=target if allowed else None,
            before=before,
            after=after,
            suitability=suitability,
            plan=plan if allowed else None,
            audit_id=entry.id,
        ),
        sources=[
            *optimised.sources,
            Source(id="audit_log", ref=f"audit entry {entry.id}", as_of=entry.at.date()),
        ],
        warnings=[
            f"Simulation using {NAMES[method]} weights. No order is sent anywhere.",
            "The suitability limits are assumptions made for this demo, not regulation.",
            "Tax on gains is not included.",
        ],
    )
