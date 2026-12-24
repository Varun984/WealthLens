from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.core.models import ToolResult
from app.core.store import PortfolioStore
from app.costs.tool import CostReport, costs_tool
from app.market.cache import MarketCache

router = APIRouter(prefix="/portfolios/{portfolio_id}/costs", tags=["costs"])


@router.get("")
def costs(
    portfolio_id: str, settings: Annotated[Settings, Depends(get_settings)]
) -> ToolResult[CostReport]:
    portfolio = PortfolioStore(settings.database_path).load(portfolio_id)
    return costs_tool(portfolio, MarketCache(settings.cache_dir))
