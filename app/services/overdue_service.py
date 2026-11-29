"""Overdue review list for knowledge-base administrators."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import ensure_utc, utcnow
from app.principal import Principal
from app.models import STATUS_PUBLISHED, Document, DocumentCategory
from app.services.review_service import ReviewFailure


def list_overdue_documents(
    *,
    session: Session,
    principal: Principal,
    now: datetime | None = None,
    owner_id: str | None = None,
    category: str | None = None,
    limit: int = 50,
) -> list[dict]:
    if principal.role != "kb_admin":
        raise ReviewFailure(403, "only a knowledge-base admin can view the overdue review list")

    moment = ensure_utc(now) if now is not None else utcnow()

    statement = (
        select(Document, DocumentCategory)
        .join(DocumentCategory, Document.category_id == DocumentCategory.id)
        .where(
            Document.org_id == principal.org_id,
            Document.deleted_at.is_(None),
            DocumentCategory.deleted_at.is_(None),
            Document.status == STATUS_PUBLISHED,
            Document.next_review_at.is_not(None),
            Document.next_review_at < moment,
        )
    )
    if owner_id:
        statement = statement.where(Document.owner_id == owner_id)
    if category:
        statement = statement.where(DocumentCategory.code == category)
    statement = statement.order_by(Document.next_review_at.asc()).limit(limit)

    rows = session.execute(statement).all()
    today = moment.date()
    items: list[dict] = []
    for document, category_row in rows:
        due_at = ensure_utc(document.next_review_at)
        items.append(
            {
                "document_id": document.id,
                "title": document.title,
                "owner_id": document.owner_id,
                "category_code": category_row.code,
                "category_name": category_row.name,
                "next_review_at": due_at,
                "days_overdue": (today - due_at.date()).days,
                "status": document.status,
            }
        )
    return items
