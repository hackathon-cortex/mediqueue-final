"""AI decision-support API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, get_client_ip, require_permission
from app.modules.ai import service
from app.modules.ai.schemas import (
    TriageAssessmentRead,
    TriageOverrideRequest,
    TriageRequest,
)

router = APIRouter(tags=["AI Decision Support"])


@router.post(
    "/ai/triage",
    response_model=TriageAssessmentRead,
    status_code=status.HTTP_201_CREATED,
)
async def assess_triage(
    payload: TriageRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("ai:triage")),
    db: AsyncSession = Depends(get_db),
) -> TriageAssessmentRead:
    """Assess urgency and specialty from en/hi/gu symptoms, age, and vitals."""
    assessment = await service.run_triage(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return TriageAssessmentRead.model_validate(assessment)


@router.patch("/triage/{triage_id}/override", response_model=TriageAssessmentRead)
async def override_or_confirm_triage(
    triage_id: uuid.UUID,
    payload: TriageOverrideRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("ai:override")),
    db: AsyncSession = Depends(get_db),
) -> TriageAssessmentRead:
    """Staff confirm or override AI triage (mandatory reason on override)."""
    assessment = await service.decide_triage(
        db,
        triage_id=triage_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return TriageAssessmentRead.model_validate(assessment)
