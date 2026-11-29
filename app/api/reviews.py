"""Overdue review list endpoint."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.deps import Principal, get_now, get_principal, get_session
from app.schemas import OverdueResponse
from app.services.overdue_service import list_overdue_documents
from app.services.review_service import ReviewFailure

router = APIRouter(prefix="/api/kb", tags=["review"])


@router.get("/reviews/overdue", response_model=OverdueResponse)
def get_overdue_reviews(
    principal: Annotated[Principal, Depends(get_principal)],
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
    owner_id: Annotated[str | None, Query(max_length=36)] = None,
    category: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> OverdueResponse:
    try:
        items = list_overdue_documents(
            session=session,
            principal=principal,
            now=now,
            owner_id=owner_id,
            category=category,
            limit=limit,
        )
    except ReviewFailure as failure:
        raise HTTPException(status_code=failure.status_code, detail=failure.detail) from failure
    return OverdueResponse(total=len(items), items=items)
