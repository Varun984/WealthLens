from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile

from app.config import Settings, get_settings
from app.core.models import Portfolio, ToolResult
from app.core.store import PortfolioStore
from app.ingest.demo import DEMO_BROKER, DEMO_CAS, DEMO_PASSWORD
from app.ingest.tool import get_portfolio, ingest_files
from app.market.cache import MarketCache

router = APIRouter(prefix="/portfolios", tags=["ingest"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _read(upload: UploadFile | None, limit: int) -> bytes | None:
    if upload is None:
        return None
    content = upload.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Files must be under {limit // 2**20} MB")
    return content


@router.post("/{portfolio_id}/demo")
def load_demo(portfolio_id: str, settings: SettingsDep) -> ToolResult[Portfolio]:
    """Load the synthetic demo family without choosing any files."""
    return ingest_files(
        portfolio_id=portfolio_id,
        cas_pdf=(settings.demo_dir / DEMO_CAS).read_bytes(),
        cas_password=DEMO_PASSWORD,
        broker_csv=(settings.demo_dir / DEMO_BROKER).read_bytes(),
        cache=MarketCache(settings.cache_dir),
        store=PortfolioStore(settings.database_path),
    )


@router.post("/{portfolio_id}/ingest")
def ingest(
    portfolio_id: str,
    settings: SettingsDep,
    cas_pdf: UploadFile | None = None,
    broker_csv: UploadFile | None = None,
    cas_password: Annotated[str, Form()] = "",
) -> ToolResult[Portfolio]:
    if not settings.uploads_enabled:
        raise HTTPException(403, "Uploads are off on this site. Use the demo family")
    return ingest_files(
        portfolio_id=portfolio_id,
        cas_pdf=_read(cas_pdf, settings.max_upload_bytes),
        cas_password=cas_password,
        broker_csv=_read(broker_csv, settings.max_upload_bytes),
        cache=MarketCache(settings.cache_dir),
        store=PortfolioStore(settings.database_path),
    )


@router.get("/{portfolio_id}")
def read(portfolio_id: str, settings: SettingsDep) -> ToolResult[Portfolio]:
    return get_portfolio(portfolio_id, store=PortfolioStore(settings.database_path))
