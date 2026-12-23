from decimal import Decimal
from pathlib import Path

import pytest

from app.core.models import Holding, Portfolio, Source
from app.core.store import PortfolioNotFoundError, PortfolioStore


@pytest.fixture
def store(tmp_path: Path) -> PortfolioStore:
    return PortfolioStore(tmp_path / "nested" / "test.db")


def make(holding: Holding, **changes: object) -> Portfolio:
    source = Source(id="broker_csv", ref="upload", as_of=holding.as_of)
    return Portfolio(id="p1", holdings=[holding.model_copy(update=changes)], sources=[source])


def test_round_trip_keeps_exact_decimals(store: PortfolioStore, holding: Holding) -> None:
    portfolio = make(holding, units=Decimal("1234.567"), value=Decimal("0.10"))
    store.save(portfolio)
    assert store.load("p1") == portfolio


def test_saving_again_replaces_the_portfolio(store: PortfolioStore, holding: Holding) -> None:
    store.save(make(holding))
    replacement = make(holding, units=Decimal("99"))
    store.save(replacement)
    assert store.load("p1") == replacement


def test_data_survives_reopening(tmp_path: Path, holding: Holding) -> None:
    PortfolioStore(tmp_path / "a.db").save(make(holding))
    assert PortfolioStore(tmp_path / "a.db").load("p1") == make(holding)


def test_unknown_portfolio(store: PortfolioStore) -> None:
    with pytest.raises(PortfolioNotFoundError, match="nope"):
        store.load("nope")
