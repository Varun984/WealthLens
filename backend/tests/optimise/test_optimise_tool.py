import pytest

from app.backtest.config import TEST_START
from app.config import get_settings
from app.core.models import Holding, Portfolio, ToolResult
from app.market.cache import MarketCache
from app.optimise.rahrl import STOCK_CAP
from app.optimise.saved import load_policies
from app.optimise.tool import (
    Method,
    OptimiseError,
    OptimiseReport,
    compare,
    optimise_tool,
    stock_sleeve,
)


@pytest.fixture(scope="module")
def result(demo_portfolio: Portfolio) -> ToolResult[OptimiseReport]:
    settings = get_settings()
    return optimise_tool(demo_portfolio, MarketCache(settings.cache_dir), settings.policies_path)


def test_policies_never_saw_the_test_period() -> None:
    saved, agents = load_policies(get_settings().policies_path)
    assert saved.train_end == str(TEST_START.date())
    assert len(agents) >= 5


def test_same_stocks_dates_and_costs_for_every_method(result: ToolResult[OptimiseReport]) -> None:
    test = result.data.comparison.backtest
    assert set(test.benchmarks) == {"Mean-variance", "Equal weights"}
    assert str(test.start) >= str(TEST_START.date())
    assert test.cost_per_trade > 0


def test_targets_respect_the_cap_and_add_up(result: ToolResult[OptimiseReport]) -> None:
    for method in Method:
        target = result.data.comparison.targets[method]
        assert max(w.weight for w in target.weights) <= STOCK_CAP + 1e-9
        assert sum(w.weight for w in target.weights) + target.cash == pytest.approx(1)


def test_every_seed_is_reported(result: ToolResult[OptimiseReport]) -> None:
    _, agents = load_policies(get_settings().policies_path)
    assert len(result.data.comparison.seed_sharpes) == len(agents)


def test_results_are_repeatable(result: ToolResult[OptimiseReport]) -> None:
    settings = get_settings()
    assert compare(MarketCache(settings.cache_dir), settings.policies_path) == (
        result.data.comparison
    )


def test_sleeve_covers_direct_stocks_only(holding: Holding) -> None:
    fund = holding.model_copy(update={"isin": "INF879O01027", "name": "A fund"})
    other = holding.model_copy(update={"isin": "INE154A01025", "name": "ITC"})
    portfolio = Portfolio(id="p", holdings=[holding, fund, other])
    sleeve = stock_sleeve(portfolio, {holding.isin: "Infosys"}, {holding.isin, other.isin})
    assert sleeve.value == pytest.approx(11180)
    assert sleeve.share_of_portfolio == pytest.approx(1 / 3)
    assert sleeve.left_alone == ["ITC"]


def test_no_direct_stocks_is_an_error(holding: Holding) -> None:
    portfolio = Portfolio(id="p", holdings=[holding])
    with pytest.raises(OptimiseError, match="no direct stocks"):
        stock_sleeve(portfolio, {}, set())
