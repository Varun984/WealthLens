from decimal import Decimal

import pytest

from app.core.models import AssetClass, Holding, Portfolio
from app.risk.allocation import allocation, concentration, sector_exposure


@pytest.fixture
def portfolio(holding: Holding) -> Portfolio:
    """600 Infosys, 300 in a fund, 100 gold."""

    def make(isin: str, asset_class: AssetClass, value: int, owner: str = "Rajesh") -> Holding:
        return holding.model_copy(
            update={
                "isin": isin, "name": isin, "asset_class": asset_class,
                "value": Decimal(value), "owner": owner,
            }
        )  # fmt: skip

    return Portfolio(
        id="p",
        holdings=[
            make("INE009A01021", AssetClass.EQUITY, 400),
            make("INE009A01021", AssetClass.EQUITY, 200, owner="Priya"),
            make("INF179K01YV8", AssetClass.EQUITY, 300),
            make("INF204KB17I5", AssetClass.GOLD, 100),
        ],
    )


def test_allocation_by_asset_class_and_owner(portfolio: Portfolio) -> None:
    result = allocation(portfolio)
    assert result.by_asset_class == pytest.approx({"equity": 0.9, "gold": 0.1})
    assert result.by_owner == pytest.approx({"Rajesh": 0.8, "Priya": 0.2})


def test_concentration_combines_owners(portfolio: Portfolio) -> None:
    result = concentration(portfolio)
    assert result.hhi == pytest.approx(0.36 + 0.09 + 0.01)
    assert result.effective_holdings == pytest.approx(1 / 0.46)
    assert result.top5_weight == pytest.approx(1.0)
    assert [t.weight for t in result.top5] == pytest.approx([0.6, 0.3, 0.1])


def test_top5_ignores_the_sixth(holding: Holding) -> None:
    isins = ["INE002A01018", "INE040A01034", "INE090A01021", "INE009A01021", "INE467B01029",
             "INE154A01025"]  # fmt: skip
    rows = [holding.model_copy(update={"isin": i, "value": Decimal(100)}) for i in isins]
    result = concentration(Portfolio(id="p", holdings=rows))
    assert result.top5_weight == pytest.approx(5 / 6)
    assert result.hhi == pytest.approx(1 / 6)


def test_sector_exposure_looks_through_funds(portfolio: Portfolio) -> None:
    # The fund is 50% Infosys, 40% HDFC Bank and 10% not broken down.
    funds = {"INF179K01YV8": {"INE009A01021": 0.5, "INE040A01034": 0.4}}
    sectors = {"INE009A01021": "IT", "INE040A01034": "Financials"}
    result = sector_exposure(portfolio, funds, sectors)
    assert result.weights == pytest.approx(
        {"IT": (600 + 150) / 900, "Financials": 120 / 900, "Not broken down": 30 / 900}
    )
    assert sum(result.weights.values()) == pytest.approx(1)


def test_fund_with_no_disclosure_is_not_broken_down(portfolio: Portfolio) -> None:
    result = sector_exposure(portfolio, {}, {"INE009A01021": "IT"})
    assert result.weights["Not broken down"] == pytest.approx(300 / 900)
