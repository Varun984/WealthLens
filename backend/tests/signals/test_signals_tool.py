import pandas as pd
import pytest

from app.backtest.config import TEST_START
from app.core.models import ToolResult
from app.market.cache import MarketCache
from app.signals.tool import SignalsReport, signals_tool


@pytest.fixture(scope="module")
def result() -> ToolResult[SignalsReport]:
    from app.config import get_settings

    return signals_tool(MarketCache(get_settings().cache_dir))


def test_every_signal_has_an_out_of_sample_backtest(result: ToolResult[SignalsReport]) -> None:
    report = result.data
    for signal in (report.momentum, report.valuation, report.regime):
        test = signal.backtest
        assert pd.Timestamp(test.start) >= TEST_START
        assert test.cost_per_trade > 0
        assert test.benchmarks
        assert 0 < test.strategy.max_drawdown < 1


def test_limits_are_stated(result: ToolResult[SignalsReport]) -> None:
    assert any("survivorship" in w for w in result.warnings)


def test_sources(result: ToolResult[SignalsReport]) -> None:
    assert {s.id for s in result.sources} == {"prices", "navs", "nifty50", "index_valuation"}


def test_index_benchmark_looks_like_the_nifty(result: ToolResult[SignalsReport]) -> None:
    nifty = result.data.regime.backtest.benchmarks["Nifty 50 ETF, held"]
    assert 0.35 < nifty.max_drawdown < 0.40  # the index fell 38% in early 2020
    assert 0.08 < nifty.cagr < 0.18
