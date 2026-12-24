from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.core.models import ToolResult
from app.core.precomputed import precomputed
from app.market.cache import MarketCache
from app.signals.tool import SignalsReport, signals_tool

router = APIRouter(prefix="/signals", tags=["signals"])


@lru_cache(maxsize=2)
def _report(cache_dir: Path, version: str) -> ToolResult[SignalsReport]:
    """Takes seconds to compute and depends only on the cached data, so keep it per version."""
    return precomputed(
        get_settings().results_dir,
        "signals",
        ToolResult[SignalsReport],
        lambda: signals_tool(MarketCache(cache_dir)),
    )


@router.get("")
def signals(settings: Annotated[Settings, Depends(get_settings)]) -> ToolResult[SignalsReport]:
    return _report(settings.cache_dir, MarketCache(settings.cache_dir).version())
