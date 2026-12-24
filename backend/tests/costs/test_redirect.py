import pytest

from app.core.models import Portfolio
from app.costs.redirect import future_value, redirect_gain, redirect_tool
from app.market.cache import MarketCache


def test_future_value_by_hand() -> None:
    assert future_value(100, 0.0, 12) == pytest.approx(1200)
    # One instalment for a year at 21%, paid monthly: two months are 1.21 ** (2 / 12) apart.
    step = 1.21 ** (1 / 12)
    assert future_value(100, 0.21, 2) == pytest.approx(100 * step**2 + 100 * step)


def test_no_commission_means_no_gain() -> None:
    assert redirect_gain(1000, 0.0, 0.10, 10) == pytest.approx(0)
    assert redirect_gain(1000, 0.01, 0.10, 10) > 0


def test_the_demo_family_sends_65000_a_month_to_regular_plans(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    plan = redirect_tool(demo_portfolio, cache, 10).data
    assert plan is not None
    assert plan.monthly_total == 65_000
    assert len(plan.instalments) == 3
    assert plan.gain_over_keeping == pytest.approx(sum(i.gain for i in plan.instalments))
