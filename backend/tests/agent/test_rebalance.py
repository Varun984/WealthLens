from decimal import Decimal
from pathlib import Path

import pytest

from app.agent.rebalance import RebalanceProposal, rebalance_tool
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.config import Settings
from app.core.models import Portfolio, ToolResult
from app.execution.orders import Side
from app.market.cache import MarketCache
from app.optimise.tool import Method


@pytest.fixture
def log(tmp_path: Path) -> AuditLog:
    return AuditLog(tmp_path / "audit.db")


def _propose(
    portfolio: Portfolio, settings: Settings, log: AuditLog, method: Method, profile: Profile
) -> ToolResult[RebalanceProposal]:
    cache = MarketCache(settings.cache_dir)
    return rebalance_tool(portfolio, cache, settings.policies_path, log, method, profile)


@pytest.mark.parametrize("method", list(Method))
def test_aggressive_family_gets_orders(
    demo_portfolio: Portfolio, settings: Settings, log: AuditLog, method: Method
) -> None:
    data = _propose(demo_portfolio, settings, log, method, Profile.AGGRESSIVE).data
    assert data.suitability.suitable
    assert data.plan is not None
    assert data.plan.simulated
    assert data.plan.cash_left >= 0
    sold = sum(o.value for o in data.plan.orders if o.side is Side.SELL)
    bought = sum(o.value for o in data.plan.orders if o.side is Side.BUY)
    assert bought + data.plan.estimated_cost <= sold
    assert log.entries("demo")[-1].event == "rebalance_proposed"


def test_conservative_family_is_blocked_and_logged(
    demo_portfolio: Portfolio, settings: Settings, log: AuditLog
) -> None:
    data = _propose(demo_portfolio, settings, log, Method.MEAN_VARIANCE, Profile.CONSERVATIVE).data
    assert not data.suitability.suitable
    assert data.plan is None
    assert data.target is None
    entry = log.entries("demo")[-1]
    assert entry.id == data.audit_id
    assert entry.event == "rebalance_blocked"
    assert any("limit is 40%" in r for r in entry.details["reasons"])
    assert len(entry.details["holdings"]) == len(demo_portfolio.holdings)


def test_starting_exposure_matches_the_holdings(
    demo_portfolio: Portfolio, settings: Settings, log: AuditLog
) -> None:
    data = _propose(demo_portfolio, settings, log, Method.RA_HRL, Profile.AGGRESSIVE).data
    equity = sum(
        (h.value for h in demo_portfolio.holdings if "equity" in h.asset_class), Decimal(0)
    )
    assert data.before.equity == pytest.approx(float(equity / demo_portfolio.total_value))
    # Stocks swap for stocks and cash, so equity can only fall by the cash left over.
    assert data.after.equity <= data.before.equity + 1e-3
