from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.audit import RecordingAuditLog, SqlAuditLog
from app.models import AuditLog
from app.services.review_service import review_document
from tests.conftest import FROZEN_NOW


@pytest.mark.parametrize(
    ("action", "reason", "expected_status"),
    [
        ("confirm", "still valid", "published"),
        ("update", "new version coming", "update_required"),
        ("offline", "superseded", "offline"),
    ],
)
def test_every_review_writes_exactly_one_audit_event(
    session, make_document, owner_principal, action, reason, expected_status
):
    document = make_document(next_review_at=FROZEN_NOW)
    audit = RecordingAuditLog()

    review_document(
        session=session,
        principal=owner_principal,
        document_id=document.id,
        action=action,
        reason=reason,
        audit_log=audit,
        now=FROZEN_NOW,
    )

    assert len(audit.events) == 1
    event = audit.events[0]
    assert event.action == "kb.document.review"
    assert event.entity_type == "kb_document"
    assert event.entity_id == document.id
    assert event.actor_id == owner_principal.user_id
    assert event.actor_role == "member"
    assert event.before["status"] == "published"
    assert event.after["status"] == expected_status
    assert event.reason == reason


def test_sql_audit_adapter_persists_one_row_per_review(
    session, make_document, owner_principal
):
    document = make_document(next_review_at=FROZEN_NOW)
    audit = SqlAuditLog(session)

    review_document(
        session=session,
        principal=owner_principal,
        document_id=document.id,
        action="confirm",
        reason="checked",
        audit_log=audit,
        now=FROZEN_NOW,
    )

    rows = session.scalars(select(AuditLog)).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.entity_id == document.id
    assert row.action == "kb.document.review"
    assert row.before_state["status"] == "published"
    assert row.after_state["next_review_at"] == (FROZEN_NOW + timedelta(days=90)).isoformat()
    assert row.reason == "checked"


def test_two_reviews_write_two_rows(session, make_document, owner_principal):
    document = make_document(next_review_at=FROZEN_NOW)
    audit = SqlAuditLog(session)

    for _ in range(2):
        review_document(
            session=session,
            principal=owner_principal,
            document_id=document.id,
            action="confirm",
            reason=None,
            audit_log=audit,
            now=FROZEN_NOW,
        )

    total = session.scalar(select(func.count()).select_from(AuditLog))
    assert total == 2


def test_rejected_reviews_write_no_audit_row(session, make_document, other_principal):
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)
    audit = SqlAuditLog(session)

    with pytest.raises(Exception):
        review_document(
            session=session,
            principal=other_principal,
            document_id=document.id,
            action="confirm",
            reason=None,
            audit_log=audit,
            now=FROZEN_NOW,
        )

    assert session.scalar(select(func.count()).select_from(AuditLog)) == 0
