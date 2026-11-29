"""Review decisions: confirm, update, offline, with permission and audit handling."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEvent, AuditLogPort
from app.clock import ensure_utc, utcnow
from app.principal import Principal
from app.models import (
    STATUS_OFFLINE,
    STATUS_PUBLISHED,
    STATUS_UPDATE_REQUIRED,
    Document,
    DocumentCategory,
    DocumentReview,
)


class ReviewFailure(Exception):
    """Domain failure carrying the HTTP status the API should return."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass(frozen=True)
class ReviewOutcome:
    document_id: str
    action: str
    status: str
    previous_next_review_at: datetime | None
    next_review_at: datetime | None
    review_cycle_days: int | None
    audit_id: str


def _iso(value: datetime | None) -> str | None:
    return ensure_utc(value).isoformat() if value is not None else None


def _document_state(document: Document) -> dict:
    return {
        "status": document.status,
        "next_review_at": _iso(document.next_review_at),
        "last_reviewed_at": _iso(document.last_reviewed_at),
        "owner_id": document.owner_id,
        "category_id": document.category_id,
    }


def review_document(
    *,
    session: Session,
    principal: Principal,
    document_id: str,
    action: str,
    reason: str | None,
    audit_log: AuditLogPort,
    now: datetime | None = None,
) -> ReviewOutcome:
    moment = ensure_utc(now) if now is not None else utcnow()

    document = session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.org_id == principal.org_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise ReviewFailure(404, "document not found")

    is_admin = principal.role == "kb_admin"
    if not is_admin and principal.user_id != document.owner_id:
        raise ReviewFailure(403, "only the document owner or a knowledge-base admin may review this document")

    cleaned_reason = (reason or "").strip()
    if action == "offline" and not cleaned_reason:
        raise ReviewFailure(422, "reason is required when a document is taken offline")
    if action not in ("confirm", "update", "offline"):
        raise ReviewFailure(422, "unsupported review action: " + str(action))

    before = _document_state(document)
    previous_next_review_at = document.next_review_at
    cycle_days: int | None = None
    new_next_review_at: datetime | None = document.next_review_at

    if action == "confirm":
        category = session.get(DocumentCategory, document.category_id)
        if category is None or category.deleted_at is not None:
            raise ReviewFailure(422, "document category is not configured; cannot apply a review cycle")
        cycle_days = category.review_cycle_days
        new_next_review_at = moment + timedelta(days=cycle_days)
        document.status = STATUS_PUBLISHED
        document.next_review_at = new_next_review_at
        document.last_reviewed_at = moment
    elif action == "update":
        document.status = STATUS_UPDATE_REQUIRED
        document.next_review_at = None
        new_next_review_at = None
    else:
        document.status = STATUS_OFFLINE
        document.next_review_at = None
        new_next_review_at = None

    document.updated_at = moment
    document.updated_by = principal.user_id

    session.add(
        DocumentReview(
            org_id=document.org_id,
            document_id=document.id,
            action=action,
            reason=cleaned_reason or None,
            actor_id=principal.user_id,
            actor_role=principal.role,
            previous_status=before["status"],
            new_status=document.status,
            previous_next_review_at=previous_next_review_at,
            new_next_review_at=new_next_review_at,
            created_at=moment,
        )
    )

    after = _document_state(document)
    audit_id = audit_log.record(
        AuditEvent(
            org_id=document.org_id,
            actor_id=principal.user_id,
            actor_role=principal.role,
            action="kb.document.review",
            entity_type="kb_document",
            entity_id=document.id,
            before=before,
            after=after,
            reason=cleaned_reason or None,
        )
    )
    session.commit()

    return ReviewOutcome(
        document_id=document.id,
        action=action,
        status=document.status,
        previous_next_review_at=previous_next_review_at,
        next_review_at=new_next_review_at,
        review_cycle_days=cycle_days,
        audit_id=audit_id,
    )
