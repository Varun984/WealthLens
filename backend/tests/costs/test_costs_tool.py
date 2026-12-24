from pathlib import Path

import pytest

from app.agent.switch import fund_switch_tool
from app.compliance.audit import AuditLog
from app.compliance.profile import Profile
from app.core.models import Portfolio
from app.costs.switch import Strategy
from app.costs.tool import _ahead_for_good, costs_tool, monthly_sip, switch_tool
from app.market.cache import MarketCache


def test_only_regular_plans_cost_commission(demo_portfolio: Portfolio, cache: MarketCache) -> None:
    data = costs_tool(demo_portfolio, cache).data
    assert {f.name for f in data.funds if f.plan == "regular"} == {
        "HDFC Large Cap Fund (Regular)",
        "ICICI Prudential Large Cap Fund (Regular)",
        "Axis Midcap Fund (Regular)",
        "HDFC Corporate Bond Fund (Regular)",
    }
    assert all((f.commission_inr or 0) > 0 for f in data.funds if f.plan == "regular")
    assert all(f.commission_inr == 0 for f in data.funds if f.plan == "direct")
    assert data.commission_inr == pytest.approx(sum(f.commission_inr or 0 for f in data.funds))


def test_measured_commission_agrees_with_the_published_expense_ratios(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    # Axis publishes total expense ratios of 1.79% and 0.80% for October 2026.
    axis = next(f for f in costs_tool(demo_portfolio, cache).data.funds if "Axis" in f.name)
    assert axis.commission_rate == pytest.approx(0.0179 - 0.0080, abs=0.0005)


def test_the_two_large_cap_funds_duplicate_most(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    data = costs_tool(demo_portfolio, cache).data
    top = data.duplicates[0]
    assert "HDFC Large" in top.fund_a + top.fund_b
    assert "ICICI Prudential Large" in top.fund_a + top.fund_b
    assert 1_500_000 < top.value < 2_500_000


def test_sips_are_found_from_the_last_three_months(demo_portfolio: Portfolio) -> None:
    assert monthly_sip(demo_portfolio, "Rajesh Sharma", "INF179K01BE2") == 25_000
    assert monthly_sip(demo_portfolio, "Rajesh Sharma", "INF179K01DC2") == 0


def test_the_bond_fund_is_not_worth_switching(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    plan = switch_tool(demo_portfolio, cache, 10).data
    options = {o.strategy: o for o in plan.options}
    assert plan.best is Strategy.SELECTED
    assert "HDFC Corporate Bond Fund (Regular)" not in options[Strategy.SELECTED].funds
    assert len(options[Strategy.SELECTED].funds) == 3
    assert options[Strategy.KEEP].gain_over_keeping == 0
    assert 1 < (plan.break_even_years or 0) <= 4
    moved = plan.steps[0]
    out = sum(m.sold - m.reinvested for m in moved.moves)
    assert out == pytest.approx(moved.tax + moved.exit_load + moved.levies, abs=0.1)


def test_the_break_even_year_must_last() -> None:
    assert _ahead_for_good([-1, 2, -1, 3, 4]) == 4
    assert _ahead_for_good([-1, -2]) is None


def test_a_short_horizon_does_not_favour_switching_everything(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    options = {o.strategy: o for o in switch_tool(demo_portfolio, cache, 1).data.options}
    assert options[Strategy.NOW].gain_over_keeping < 0


def test_unknown_purchase_dates_leave_a_fund_out(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    lots = [x for x in demo_portfolio.lots if x.isin != "INF846K01859"]
    result = switch_tool(demo_portfolio.model_copy(update={"lots": lots}), cache, 10)
    assert any(w.startswith("Axis Midcap Fund (Regular) is left out") for w in result.warnings)
    assert not any("Axis" in f for o in result.data.options for f in o.funds)


@pytest.mark.parametrize("profile", list(Profile))
def test_a_switch_keeps_the_mix_so_every_profile_may_have_it(
    demo_portfolio: Portfolio,
    cache: MarketCache,
    tmp_path: Path,
    profile: Profile,
) -> None:
    log = AuditLog(tmp_path / "audit.db")
    result = fund_switch_tool(demo_portfolio, cache, log, profile, 10)
    assert result.data.plan is not None
    entry = log.entries("demo")[-1]
    assert (entry.id, entry.event) == (result.data.audit_id, "switch_proposed")
    outside = any("already outside" in w for w in result.warnings)
    assert outside is not result.data.suitability.suitable
