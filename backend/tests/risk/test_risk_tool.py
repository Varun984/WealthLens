from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.models import Holding, Portfolio
from app.core.store import PortfolioStore
from app.ingest.tool import ingest_files
from app.market.cache import MarketCache
from app.risk.tool import RiskError, allocation_tool, market_risk_tool, overlap_tool


@pytest.fixture
def demo(demo_dir: Path, cache: MarketCache, tmp_path: Path) -> Portfolio:
    from scripts.generate_demo import DEMO_PASSWORD

    return ingest_files(
        portfolio_id="demo",
        cas_pdf=(demo_dir / "sharma_cas.pdf").read_bytes(),
        cas_password=DEMO_PASSWORD,
        broker_csv=(demo_dir / "sharma_broker.csv").read_bytes(),
        cache=cache,
        store=PortfolioStore(tmp_path / "t.db"),
    ).data


def test_allocation_of_the_demo_family(demo: Portfolio, cache: MarketCache) -> None:
    result = allocation_tool(demo, cache)
    assert sum(result.data.allocation.by_asset_class.values()) == pytest.approx(1)
    assert sum(result.data.sectors.weights.values()) == pytest.approx(1)
    assert max(result.data.sectors.weights, key=result.data.sectors.weights.__getitem__) == (
        "Financial Services"
    )
    assert "fund_holdings" in {s.id for s in result.sources}


def test_market_risk_of_the_demo_family(demo: Portfolio, cache: MarketCache) -> None:
    result = market_risk_tool(demo, cache)
    risk = result.data
    assert 0.05 < risk.volatility < 0.20
    assert 0 < risk.var_95 < risk.cvar_95 < 0.05
    assert risk.var_95_inr == pytest.approx(risk.var_95 * float(demo.total_value), abs=0.01)
    assert risk.drawdown.trough.year == 2020
    assert risk.observations > 2000
    assert risk.end == date(2026, 12, 22)


def test_large_cap_funds_overlap_most(demo: Portfolio, cache: MarketCache) -> None:
    result = overlap_tool(demo, cache)
    top = result.data.pairs[0]
    assert {top.fund_a, top.fund_b} == {
        "HDFC Large Cap Fund (Regular)",
        "ICICI Prudential Large Cap Fund (Regular)",
    }
    assert 0.4 < top.overlap < 0.8
    assert any("may be higher" in w for w in result.warnings)


def test_unpriced_holding_is_an_error_not_a_guess(holding: Holding, cache: MarketCache) -> None:
    unknown = holding.model_copy(update={"isin": "US0378331005", "value": Decimal(1)})
    with pytest.raises(RiskError, match="US0378331005"):
        market_risk_tool(Portfolio(id="p", holdings=[unknown]), cache)
