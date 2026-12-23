from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.store import PortfolioNotFoundError
from app.ingest.models import IngestError
from app.ingest.router import router as ingest_router

app = FastAPI(title="WealthLens", description="Research demo. Not investment advice.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.include_router(ingest_router)


@app.exception_handler(IngestError)
def _bad_upload(_: Request, error: IngestError) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": error.details}, status_code=422)


@app.exception_handler(PortfolioNotFoundError)
def _not_found(_: Request, error: PortfolioNotFoundError) -> JSONResponse:
    return JSONResponse({"message": str(error)}, status_code=404)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
