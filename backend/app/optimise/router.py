from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.core.models import ToolResult
from app.core.store import PortfolioStore
from app.market.cache import MarketCache
from app.optimise.tool import OptimiseReport, optimise_tool

router = APIRouter(prefix="/portfolios/{portfolio_id}/optimise", tags=["optimise"])


@router.get("")
def optimise(
    portfolio_id: str, settings: Annotated[Settings, Depends(get_settings)]
) -> ToolResult[OptimiseReport]:
    portfolio = PortfolioStore(settings.database_path).load(portfolio_id)
    return optimise_tool(portfolio, MarketCache(settings.cache_dir), settings.policies_path)
