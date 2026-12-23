"""Week 1 gate: the demo files parse and match the expected holdings exactly."""

import csv
from decimal import Decimal
from pathlib import Path

import pytest

from app.config import Settings
from app.core.models import Portfolio, ToolResult
from app.core.store import PortfolioStore
from app.ingest.tool import get_portfolio, ingest_files
from app.market.cache import MarketCache
from scripts.generate_demo import DEMO_PASSWORD


@pytest.fixture
def store(tmp_path: Path) -> PortfolioStore:
    return PortfolioStore(tmp_path / "t.db")


@pytest.fixture
def result(demo_dir: Path, cache: MarketCache, store: PortfolioStore) -> ToolResult[Portfolio]:
    return ingest_files(
        portfolio_id="demo",
        cas_pdf=(demo_dir / "sharma_cas.pdf").read_bytes(),
        cas_password=DEMO_PASSWORD,
        broker_csv=(demo_dir / "sharma_broker.csv").read_bytes(),
        cache=cache,
        store=store,
    )


def test_demo_matches_expected_holdings_exactly(
    result: ToolResult[Portfolio], demo_dir: Path
) -> None:
    with (demo_dir / "expected_holdings.csv").open(encoding="utf-8", newline="") as f:
        expected = [
            (r["owner"], r["isin"], r["asset_class"], Decimal(r["units"]), Decimal(r["value"]))
            for r in csv.DictReader(f)
        ]
    actual = [(h.owner, h.isin, h.asset_class, h.units, h.value) for h in result.data.holdings]
    assert sorted(actual) == sorted(expected)


def test_demo_story(result: ToolResult[Portfolio]) -> None:
    total = result.data.total_value
    assert Decimal("2e7") <= total <= Decimal("3e7")
    large_cap = sum(h.value for h in result.data.holdings if "Large Cap" in h.name)
    assert abs(large_cap / total - Decimal("0.38")) < Decimal("0.005")


def test_result_names_its_sources(result: ToolResult[Portfolio]) -> None:
    assert [s.id for s in result.sources] == ["cas_pdf", "broker_csv", "instruments"]
    assert len(result.warnings) == 1 and "counted once" in result.warnings[0]


def test_agent_tool_reads_back_the_same_portfolio(
    result: ToolResult[Portfolio], store: PortfolioStore
) -> None:
    again = get_portfolio("demo", store=store)
    assert again.data == result.data
    assert again.sources == result.sources


def test_one_file_is_enough(cache: MarketCache, store: PortfolioStore, demo_dir: Path) -> None:
    broker = (demo_dir / "sharma_broker.csv").read_bytes()
    only = ingest_files(portfolio_id="b", broker_csv=broker, cache=cache, store=store)
    assert [s.id for s in only.sources] == ["broker_csv", "instruments"]


def test_settings_point_at_the_repo_data(settings: Settings) -> None:
    assert settings.demo_dir.is_dir()
