from __future__ import annotations

from datetime import timedelta

import pytest

from app.audit import RecordingAuditLog
from app.clock import ensure_utc
from app.services.review_service import review_document
from tests.conftest import FROZEN_NOW, ORG


@pytest.mark.parametrize(
    ("category", "cycle_days"),
    [("policy", 365), ("process", 180), ("sop", 90), ("faq", 30)],
)
def test_confirm_extends_next_review_by_category_cycle(
    session, make_document, owner_principal, category, cycle_days
):
    document = make_document(category=category, next_review_at=FROZEN_NOW - timedelta(days=2))
    audit = RecordingAuditLog()

    outcome = review_document(
        session=session,
        principal=owner_principal,
        document_id=document.id,
        action="confirm",
        reason="content still accurate",
        audit_log=audit,
        now=FROZEN_NOW,
    )

    expected = FROZEN_NOW + timedelta(days=cycle_days)
    session.refresh(document)

    assert outcome.review_cycle_days == cycle_days
    assert outcome.next_review_at == expected
    assert ensure_utc(document.next_review_at) == expected
    assert document.status == "published"
    assert ensure_utc(document.last_reviewed_at) == FROZEN_NOW
    assert len(audit.events) == 1
    event = audit.events[0]
    assert event.before["next_review_at"] == (FROZEN_NOW - timedelta(days=2)).isoformat()
    assert event.after["next_review_at"] == expected.isoformat()
    assert event.after["status"] == "published"
    assert event.org_id == ORG


def test_each_category_produces_a_different_next_review_date(
    session, make_document, owner_principal
):
    results = {}
    for category in ("policy", "process", "sop", "faq"):
        document = make_document(category=category, next_review_at=FROZEN_NOW)
        outcome = review_document(
            session=session,
            principal=owner_principal,
            document_id=document.id,
            action="confirm",
            reason=None,
            audit_log=RecordingAuditLog(),
            now=FROZEN_NOW,
        )
        results[category] = outcome.next_review_at

    assert len(set(results.values())) == 4
    assert results["policy"] == FROZEN_NOW + timedelta(days=365)
    assert results["faq"] == FROZEN_NOW + timedelta(days=30)


def test_confirm_counts_from_the_review_moment_not_the_old_due_date(
    session, make_document, owner_principal
):
    old_due = FROZEN_NOW - timedelta(days=40)
    document = make_document(category="faq", next_review_at=old_due)
    later = FROZEN_NOW + timedelta(days=5)

    outcome = review_document(
        session=session,
        principal=owner_principal,
        document_id=document.id,
        action="confirm",
        reason=None,
        audit_log=RecordingAuditLog(),
        now=later,
    )

    assert outcome.next_review_at == later + timedelta(days=30)
