from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent.model import AgentUnavailableError
from app.agent.review.router import router as review_router
from app.agent.review.store import ReviewNotFoundError
from app.agent.router import NotDemoDataError, evaluation_router
from app.agent.router import router as agent_router
from app.agent.watch.router import router as watch_router
from app.compliance.router import router as compliance_router
from app.config import get_settings
from app.core.store import PortfolioNotFoundError
from app.costs.router import router as costs_router
from app.ingest.models import IngestError
from app.ingest.router import router as ingest_router
from app.optimise.router import router as optimise_router
from app.optimise.tool import OptimiseError
from app.risk.router import router as risk_router
from app.risk.tool import RiskError
from app.signals.router import router as signals_router

app = FastAPI(title="WealthLens", description="Research demo. Not investment advice.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.include_router(ingest_router)
app.include_router(risk_router)
app.include_router(costs_router)
app.include_router(signals_router)
app.include_router(optimise_router)
app.include_router(compliance_router)
app.include_router(agent_router)
app.include_router(evaluation_router)
app.include_router(review_router)
app.include_router(watch_router)


@app.exception_handler(IngestError)
def _bad_upload(_: Request, error: IngestError) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": error.details}, status_code=422)


@app.exception_handler(RiskError)
def _cannot_measure(_: Request, error: RiskError) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": []}, status_code=422)


@app.exception_handler(OptimiseError)
def _cannot_optimise(_: Request, error: OptimiseError) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": []}, status_code=422)


@app.exception_handler(NotDemoDataError)
def _not_demo(_: Request, error: NotDemoDataError) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": []}, status_code=403)


@app.exception_handler(AgentUnavailableError)
def _unavailable(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"message": str(error), "details": []}, status_code=503)


@app.exception_handler(ReviewNotFoundError)
@app.exception_handler(PortfolioNotFoundError)
def _not_found(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"message": str(error)}, status_code=404)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
