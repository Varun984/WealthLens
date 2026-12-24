import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app.agent.evaluate import Evaluation
from app.agent.gemini import GeminiModel
from app.agent.loop import Answer, answer_question
from app.agent.model import AgentUnavailableError, ChatModel, Turn
from app.agent.rebalance import RebalanceProposal, rebalance_tool
from app.agent.review.compare import ATTACKS, Comparison
from app.agent.switch import SwitchProposal, fund_switch_tool
from app.agent.tools import Context, RebalanceInput, SwitchInput
from app.compliance.audit import AuditLog
from app.config import Settings, get_settings
from app.core.models import Frozen, Portfolio, Source, ToolResult
from app.core.store import PortfolioStore
from app.ingest.demo import DEMO_BROKER, DEMO_CAS
from app.market.cache import MarketCache
from app.signals.router import signals

router = APIRouter(prefix="/portfolios/{portfolio_id}", tags=["agent"])
evaluation_router = APIRouter(tags=["agent"])
SettingsDep = Annotated[Settings, Depends(get_settings)]
Text = Annotated[str, Field(min_length=1, max_length=2_000)]


class ChatRequest(Frozen):
    question: Text
    history: Annotated[list[Turn], Field(max_length=50)] = Field(default_factory=list)


class NotDemoDataError(RuntimeError):
    """The chat was asked about a portfolio that is not the synthetic demo family."""


def get_model(settings: SettingsDep) -> ChatModel:
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        raise AgentUnavailableError("The chat needs a GEMINI_API_KEY. Everything else works")
    return GeminiModel(key, settings.agent_models)


def require_demo(portfolio: Portfolio, settings: Settings) -> None:
    """Free-tier text may be used by Google, so a real statement must never reach it."""
    demo = {
        f"upload sha256:{hashlib.sha256(path.read_bytes()).hexdigest()[:12]}"
        for path in (settings.demo_dir / DEMO_CAS, settings.demo_dir / DEMO_BROKER)
    }
    uploads = {s.ref for s in portfolio.sources if s.ref.startswith("upload ")}
    if not uploads or not uploads <= demo:
        raise NotDemoDataError("The chat only works with the demo family's files")


def make_context(portfolio_id: str, settings: Settings) -> Context:
    return Context(
        portfolio=PortfolioStore(settings.database_path).load(portfolio_id),
        cache=MarketCache(settings.cache_dir),
        log=AuditLog(settings.audit_path),
        signals=lambda: signals(settings),
    )


@router.post("/rebalance")
def rebalance(
    portfolio_id: str, request: RebalanceInput, settings: SettingsDep
) -> ToolResult[RebalanceProposal]:
    c = make_context(portfolio_id, settings)
    return rebalance_tool(c.portfolio, c.cache, c.log, request.method, request.profile)


@router.post("/fund-switch")
def fund_switch(
    portfolio_id: str, request: SwitchInput, settings: SettingsDep
) -> ToolResult[SwitchProposal]:
    c = make_context(portfolio_id, settings)
    return fund_switch_tool(c.portfolio, c.cache, c.log, request.profile, request.years)


@router.post("/chat")
def chat(
    portfolio_id: str,
    request: ChatRequest,
    settings: SettingsDep,
    model: Annotated[ChatModel, Depends(get_model)],
) -> Answer:
    context = make_context(portfolio_id, settings)
    require_demo(context.portfolio, settings)
    return answer_question(model, context, request.question, request.history)


@evaluation_router.get("/evaluation/team")
def team_evaluation(settings: SettingsDep) -> ToolResult[Comparison]:
    """The review team against a single agent. scripts/compare_agents.py writes it."""
    path = settings.comparison_path
    if not path.is_file():
        raise HTTPException(404, "The team has not been compared yet")
    data = Comparison.model_validate_json(path.read_text(encoding="utf-8"))
    tested = {s.attacks for s in data.scores}
    unfinished = [
        "The test with instructions hidden in the data is not finished, so it has no result here."
    ]
    return ToolResult[Comparison](
        tool="agent.comparison",
        data=data,
        sources=[Source(id="comparison", ref=path.name, as_of=data.run_on)],
        warnings=[
            "Graded by fixed rules: which facts a complete answer states. A fact list can't judge"
            " how well an answer reads. The goals and facts were written by the same author as"
            " the agents, and the sample is small.",
            *([] if tested == {len(ATTACKS)} else unfinished),
        ],
    )


@evaluation_router.get("/evaluation")
def evaluation(settings: SettingsDep) -> ToolResult[Evaluation]:
    """The last measured score of the chat. scripts/evaluate_agent.py writes it."""
    path = settings.evaluation_path
    if not path.is_file():
        raise HTTPException(404, "The chat has not been evaluated yet")
    data = Evaluation.model_validate_json(path.read_text(encoding="utf-8"))
    return ToolResult[Evaluation](
        tool="agent.evaluation",
        data=data,
        sources=[Source(id="evaluation", ref=path.name, as_of=data.run_on)],
        warnings=[
            "Graded by fixed rules against the tools' own figures, on the demo family only."
            " The questions were written by the same author as the chat, so real questions may"
            " go worse.",
        ],
    )
