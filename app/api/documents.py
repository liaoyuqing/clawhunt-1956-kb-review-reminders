"""Review endpoint."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.audit import AuditLogPort
from app.deps import Principal, get_audit_log, get_now, get_principal, get_session
from app.schemas import ReviewRequest, ReviewResponse
from app.services.review_service import ReviewFailure, review_document

router = APIRouter(prefix="/api/kb", tags=["review"])


@router.post("/documents/{document_id}/review", response_model=ReviewResponse)
def submit_document_review(
    document_id: str,
    payload: ReviewRequest,
    principal: Annotated[Principal, Depends(get_principal)],
    session: Annotated[Session, Depends(get_session)],
    audit_log: Annotated[AuditLogPort, Depends(get_audit_log)],
    now: Annotated[datetime, Depends(get_now)],
) -> ReviewResponse:
    try:
        outcome = review_document(
            session=session,
            principal=principal,
            document_id=document_id,
            action=payload.action,
            reason=payload.reason,
            audit_log=audit_log,
            now=now,
        )
    except ReviewFailure as failure:
        raise HTTPException(status_code=failure.status_code, detail=failure.detail) from failure

    return ReviewResponse(
        document_id=outcome.document_id,
        action=outcome.action,
        status=outcome.status,
        previous_next_review_at=outcome.previous_next_review_at,
        next_review_at=outcome.next_review_at,
        review_cycle_days=outcome.review_cycle_days,
        audit_id=outcome.audit_id,
    )
