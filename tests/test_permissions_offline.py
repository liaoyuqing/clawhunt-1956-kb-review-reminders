from __future__ import annotations

from datetime import timedelta

import pytest

from app.audit import RecordingAuditLog
from app.clock import ensure_utc
from app.principal import Principal
from app.services.review_service import ReviewFailure, review_document
from tests.conftest import ADMIN, FROZEN_NOW, ORG, OTHER_ORG


def _review(session, principal, document, action, reason=None, audit=None):
    return review_document(
        session=session,
        principal=principal,
        document_id=document.id,
        action=action,
        reason=reason,
        audit_log=audit or RecordingAuditLog(),
        now=FROZEN_NOW,
    )


def test_owner_can_confirm(session, make_document, owner_principal):
    document = make_document(next_review_at=FROZEN_NOW)
    outcome = _review(session, owner_principal, document, "confirm")
    assert outcome.status == "published"


def test_admin_can_review_a_document_owned_by_someone_else(
    session, make_document, admin_principal
):
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)
    outcome = _review(session, admin_principal, document, "confirm", reason="admin check")
    assert outcome.status == "published"


def test_non_owner_member_is_forbidden(session, make_document, other_principal):
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)
    audit = RecordingAuditLog()

    with pytest.raises(ReviewFailure) as excinfo:
        _review(session, other_principal, document, "confirm", audit=audit)

    assert excinfo.value.status_code == 403
    session.refresh(document)
    assert ensure_utc(document.next_review_at) == FROZEN_NOW
    assert audit.events == []


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_offline_without_reason_returns_422(session, make_document, owner_principal, reason):
    document = make_document(next_review_at=FROZEN_NOW)
    audit = RecordingAuditLog()

    with pytest.raises(ReviewFailure) as excinfo:
        _review(session, owner_principal, document, "offline", reason=reason, audit=audit)

    assert excinfo.value.status_code == 422
    session.refresh(document)
    assert document.status == "published"
    assert audit.events == []


def test_offline_with_reason_takes_the_document_offline(session, make_document, owner_principal):
    document = make_document(next_review_at=FROZEN_NOW)
    audit = RecordingAuditLog()

    outcome = _review(session, owner_principal, document, "offline", reason="replaced by new policy", audit=audit)
    session.refresh(document)

    assert outcome.status == "offline"
    assert document.status == "offline"
    assert document.next_review_at is None
    assert len(audit.events) == 1
    assert audit.events[0].reason == "replaced by new policy"


def test_update_marks_the_document_as_waiting_for_a_new_version(
    session, make_document, owner_principal
):
    document = make_document(next_review_at=FROZEN_NOW)

    outcome = _review(session, owner_principal, document, "update", reason="needs a new section")
    session.refresh(document)

    assert outcome.status == "update_required"
    assert document.status == "update_required"
    assert document.next_review_at is None


def test_offline_rejects_before_permission_check_order_is_stable(
    session, make_document, other_principal
):
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)

    with pytest.raises(ReviewFailure) as excinfo:
        _review(session, other_principal, document, "offline", reason=None)

    assert excinfo.value.status_code == 403


def test_unknown_document_returns_404(session, owner_principal):
    with pytest.raises(ReviewFailure) as excinfo:
        review_document(
            session=session,
            principal=owner_principal,
            document_id="00000000-0000-4000-8000-000000000000",
            action="confirm",
            reason=None,
            audit_log=RecordingAuditLog(),
            now=FROZEN_NOW,
        )
    assert excinfo.value.status_code == 404


def test_document_from_another_org_is_not_visible(session, make_document, owner_principal):
    document = make_document(org=OTHER_ORG, next_review_at=FROZEN_NOW)
    with pytest.raises(ReviewFailure) as excinfo:
        _review(session, owner_principal, document, "confirm")
    assert excinfo.value.status_code == 404


def test_admin_from_another_org_cannot_touch_the_document(
    session, make_document, other_org_admin
):
    document = make_document(org=ORG, owner="user-someone-else", next_review_at=FROZEN_NOW)
    with pytest.raises(ReviewFailure) as excinfo:
        _review(session, other_org_admin, document, "confirm")
    assert excinfo.value.status_code == 404
