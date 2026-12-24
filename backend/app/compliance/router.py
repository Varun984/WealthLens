from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.compliance.audit import AuditEntry, AuditLog
from app.compliance.profile import QUESTIONS, Assessment, Question, assess
from app.compliance.rules import LIMITS, Limits
from app.config import Settings, get_settings
from app.core.models import Frozen, Source, ToolResult

router = APIRouter(tags=["compliance"])


class Questionnaire(Frozen):
    questions: tuple[Question, ...]
    limits: dict[str, Limits]


class AuditTrail(Frozen):
    entries: list[AuditEntry]
    intact: bool


@router.get("/questionnaire")
def questionnaire() -> Questionnaire:
    return Questionnaire(questions=QUESTIONS, limits={p.value: v for p, v in LIMITS.items()})


@router.post("/risk-profile")
def risk_profile(answers: dict[str, int]) -> Assessment:
    try:
        return assess(answers)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/portfolios/{portfolio_id}/audit")
def audit(
    portfolio_id: str, settings: Annotated[Settings, Depends(get_settings)]
) -> ToolResult[AuditTrail]:
    log = AuditLog(settings.audit_path)
    entries = log.entries(portfolio_id)
    newest = entries[-1].at.date() if entries else None
    return ToolResult[AuditTrail](
        tool="compliance.audit",
        data=AuditTrail(entries=entries, intact=log.is_intact()),
        sources=[Source(id="audit_log", ref="data/runtime/audit.db", as_of=newest or date.today())],
    )
