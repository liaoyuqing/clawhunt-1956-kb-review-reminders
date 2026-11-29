from __future__ import annotations

from datetime import timedelta

import pytest

from app.services.overdue_service import list_overdue_documents
from app.services.review_service import ReviewFailure
from tests.conftest import FROZEN_NOW, ORG, OWNER


def _seed(session, make_document):
    first = make_document(
        category="policy",
        owner=OWNER,
        next_review_at=FROZEN_NOW - timedelta(days=2),
        title="Policy handbook",
    )
    second = make_document(
        category="sop",
        owner="user-second-owner",
        next_review_at=FROZEN_NOW - timedelta(days=5),
        title="Onboarding SOP",
    )
    make_document(category="policy", owner=OWNER, next_review_at=FROZEN_NOW + timedelta(days=10))
    make_document(category="sop", owner=OWNER, next_review_at=FROZEN_NOW - timedelta(days=3), status="offline")
    make_document(category="policy", owner=OWNER, next_review_at=FROZEN_NOW - timedelta(days=4), deleted_at=FROZEN_NOW)
    make_document(category="policy", owner=OWNER, next_review_at=FROZEN_NOW - timedelta(days=6), org="org-other")
    return first, second


def test_admin_sees_overdue_documents_ordered_by_due_date(session, make_document, admin_principal):
    first, second = _seed(session, make_document)

    items = list_overdue_documents(session=session, principal=admin_principal, now=FROZEN_NOW)

    assert [item["document_id"] for item in items] == [second.id, first.id]
    assert [item["days_overdue"] for item in items] == [5, 2]
    assert items[1]["category_code"] == "policy"
    assert items[1]["category_name"] == "Policies"
    assert items[1]["status"] == "published"


def test_owner_filter(session, make_document, admin_principal):
    first, _ = _seed(session, make_document)

    items = list_overdue_documents(
        session=session, principal=admin_principal, now=FROZEN_NOW, owner_id=OWNER
    )

    assert [item["document_id"] for item in items] == [first.id]


def test_category_filter(session, make_document, admin_principal):
    _, second = _seed(session, make_document)

    items = list_overdue_documents(
        session=session, principal=admin_principal, now=FROZEN_NOW, category="sop"
    )

    assert [item["document_id"] for item in items] == [second.id]


def test_combined_filters_and_limit(session, make_document, admin_principal):
    _seed(session, make_document)

    items = list_overdue_documents(
        session=session,
        principal=admin_principal,
        now=FROZEN_NOW,
        owner_id=OWNER,
        category="policy",
        limit=1,
    )

    assert len(items) == 1
    assert items[0]["category_code"] == "policy"


def test_member_cannot_read_the_overdue_list(session, make_document, owner_principal):
    _seed(session, make_document)
    with pytest.raises(ReviewFailure) as excinfo:
        list_overdue_documents(session=session, principal=owner_principal, now=FROZEN_NOW)
    assert excinfo.value.status_code == 403


def test_admin_only_sees_own_org(session, make_document, admin_principal):
    _seed(session, make_document)
    items = list_overdue_documents(
        session=session,
        principal=admin_principal,
        now=FROZEN_NOW,
    )
    assert all(item["document_id"] for item in items)
    assert len(items) == 2
