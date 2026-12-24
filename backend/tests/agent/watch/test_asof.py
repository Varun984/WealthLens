"""The replay may only see what was known on the day."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.agent.watch.asof import AsOfCache, History, Ledger, price
from app.core.models import Portfolio
from app.costs.tool import switch_tool
from app.market.cache import MarketCache

DAY = date(2026, 3, 31)
HDFC, HDFC_DIRECT = "INF179K01BE2", "INF179K01YV8"
AXIS = "INF846K01859"


@pytest.fixture
def then(cache: MarketCache) -> AsOfCache:
    return AsOfCache(cache, DAY)


def test_nothing_after_the_day_is_visible(cache: MarketCache, then: AsOfCache) -> None:
    assert then.navs([HDFC]).index.max().date() <= DAY
    assert then.prices(["INFY.NS"], "adj_close").index.max().date() <= DAY
    assert then.index_valuation().index.max().date() <= DAY
    assert all(f.as_of <= DAY for f in then.fund_holdings().values())
    assert then.source("navs").as_of == DAY
    # The exit load rule of June 2026 was not known in March.
    assert [r.start for r in then.fund_plans()[AXIS].loads] == [date(2013, 1, 1)]
    assert len(cache.fund_plans()[AXIS].loads) == 2
    assert cache.navs([HDFC]).index.max().date() > DAY


def test_the_opening_ledger_has_no_later_purchase(
    demo_portfolio: Portfolio, then: AsOfCache
) -> None:
    portfolio = Ledger.opening(demo_portfolio, DAY).portfolio(DAY, then)
    assert portfolio.as_of == DAY
    assert max(x.bought for x in portfolio.lots) <= DAY
    held = next(h for h in portfolio.holdings if h.isin == HDFC)
    assert held.units == sum(x.units for x in portfolio.lots if x.isin == HDFC)
    assert held.value == (held.units * Decimal(str(price(then, HDFC)))).quantize(Decimal("0.01"))


def test_carrying_every_instalment_gives_back_the_statement(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    end = demo_portfolio.as_of
    ledger, day, full = Ledger.opening(demo_portfolio, DAY), DAY, History(cache.root)
    while day < end:
        day += timedelta(days=1)
        ledger = ledger.after_instalments(day, AsOfCache(full, day))
    rebuilt = ledger.portfolio(end, AsOfCache(cache, end))
    assert float(rebuilt.total_value) == pytest.approx(float(demo_portfolio.total_value), rel=1e-4)


def test_a_redirected_instalment_buys_the_direct_plan_for_the_same_rupees(
    demo_portfolio: Portfolio, cache: MarketCache
) -> None:
    day = date(2026, 4, 6)
    now = AsOfCache(cache, day)
    ledger = Ledger.opening(demo_portfolio, DAY).redirect(
        [{"from_isin": HDFC, "to_isin": HDFC_DIRECT}]
    )
    bought = [x for x in ledger.after_instalments(day, now).lots if x.bought == day]
    lot = next(x for x in bought if x.isin == HDFC_DIRECT)
    assert lot.cost == 25_000
    assert float(lot.units) * price(now, HDFC_DIRECT) == pytest.approx(25_000, rel=1e-3)
    assert not any(x.isin == HDFC for x in bought)


def test_a_switch_moves_the_units_and_uses_up_the_exemption(
    demo_portfolio: Portfolio, then: AsOfCache
) -> None:
    ledger = Ledger.opening(demo_portfolio, DAY)
    portfolio = ledger.portfolio(DAY, then)
    plan = switch_tool(portfolio, then, 10).data
    step = plan.steps[0]
    after = ledger.switch(step.moves, DAY, then)
    moved = step.moves[0]
    new = next(x for x in after.lots if x.isin == moved.to_isin and x.bought == DAY)
    assert float(new.units) * price(then, moved.to_isin) == pytest.approx(
        moved.reinvested, rel=1e-3
    )
    paid = float(portfolio.total_value) - float(after.portfolio(DAY, then).total_value)
    assert paid == pytest.approx(sum(m.sold - m.reinvested for m in step.moves), abs=50)
    taken = after.taken_in(2025)[moved.owner]
    assert taken.equity_long > 0
    # Tax already caused this year makes a second switch cost more.
    fresh = switch_tool(portfolio, then, 10).data
    again = switch_tool(portfolio, then, 10, after.taken_in(2025)).data
    tax = [next(o.tax for o in p.options if o.strategy == "switch_now") for p in (fresh, again)]
    assert tax[1] > tax[0]
