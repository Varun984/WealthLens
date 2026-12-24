from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.core.models import ToolResult
from app.core.store import PortfolioStore
from app.market.cache import MarketCache
from app.risk.tool import (
    AllocationReport,
    MarketRisk,
    OverlapReport,
    allocation_tool,
    market_risk_tool,
    overlap_tool,
)

router = APIRouter(prefix="/portfolios/{portfolio_id}/risk", tags=["risk"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/allocation")
def allocation(portfolio_id: str, settings: SettingsDep) -> ToolResult[AllocationReport]:
    portfolio = PortfolioStore(settings.database_path).load(portfolio_id)
    return allocation_tool(portfolio, MarketCache(settings.cache_dir))


@router.get("/market")
def market(portfolio_id: str, settings: SettingsDep) -> ToolResult[MarketRisk]:
    portfolio = PortfolioStore(settings.database_path).load(portfolio_id)
    return market_risk_tool(portfolio, MarketCache(settings.cache_dir))


@router.get("/overlap")
def overlap(portfolio_id: str, settings: SettingsDep) -> ToolResult[OverlapReport]:
    portfolio = PortfolioStore(settings.database_path).load(portfolio_id)
    return overlap_tool(portfolio, MarketCache(settings.cache_dir))
