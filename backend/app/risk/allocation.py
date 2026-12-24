"""What the family owns, how concentrated it is, and which sectors sit underneath."""

from collections.abc import Mapping
from typing import Annotated

from pydantic import Field

from app.core.models import AssetClass, Frozen, Portfolio

UNKNOWN_SECTOR = "Not broken down"


class Allocation(Frozen):
    by_asset_class: dict[str, float]
    by_owner: dict[str, float]


class Weight(Frozen):
    isin: str
    name: str
    weight: float


class Concentration(Frozen):
    top5: list[Weight]
    top5_weight: float
    hhi: Annotated[float, Field(description="Sum of squared weights, from 1/n to 1")]
    effective_holdings: Annotated[float, Field(description="1 / HHI")]


class SectorExposure(Frozen):
    """Share of the family's Indian equity, with equity funds split into what they hold."""

    weights: dict[str, float]


def _shares(amounts: Mapping[str, float]) -> dict[str, float]:
    total = sum(amounts.values())
    return {k: v / total for k, v in sorted(amounts.items(), key=lambda kv: -kv[1])}


def _add(amounts: dict[str, float], key: str, value: float) -> None:
    amounts[key] = amounts.get(key, 0.0) + value


def allocation(portfolio: Portfolio) -> Allocation:
    classes: dict[str, float] = {}
    owners: dict[str, float] = {}
    for h in portfolio.holdings:
        _add(classes, h.asset_class.value, float(h.value))
        _add(owners, h.owner, float(h.value))
    return Allocation(by_asset_class=_shares(classes), by_owner=_shares(owners))


def concentration(portfolio: Portfolio) -> Concentration:
    """Measured per security across the whole family, so two owners of one stock count once."""
    names = {h.isin: h.name for h in portfolio.holdings}
    amounts: dict[str, float] = {}
    for h in portfolio.holdings:
        _add(amounts, h.isin, float(h.value))
    weights = _shares(amounts)
    top5 = [Weight(isin=i, name=names[i], weight=w) for i, w in list(weights.items())[:5]]
    hhi = sum(w * w for w in weights.values())
    return Concentration(
        top5=top5,
        top5_weight=sum(t.weight for t in top5),
        hhi=hhi,
        effective_holdings=1 / hhi,
    )


def sector_exposure(
    portfolio: Portfolio, funds: Mapping[str, Mapping[str, float]], sectors: Mapping[str, str]
) -> SectorExposure:
    """``funds`` maps a fund's ISIN to its company weights; ``sectors`` maps a company's ISIN."""
    amounts: dict[str, float] = {}
    for h in portfolio.holdings:
        if h.asset_class is not AssetClass.EQUITY:
            continue
        value = float(h.value)
        companies = funds.get(h.isin)
        if companies is None:
            _add(amounts, sectors.get(h.isin, UNKNOWN_SECTOR), value)
            continue
        for isin, weight in companies.items():
            _add(amounts, sectors.get(isin, UNKNOWN_SECTOR), value * weight)
        # Cash, small positions the fund lumps together, and anything else undisclosed.
        _add(amounts, UNKNOWN_SECTOR, value * (1 - sum(companies.values())))
    return SectorExposure(weights=_shares(amounts) if amounts else {})
