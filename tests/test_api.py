from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.audit import RecordingAuditLog
from app.deps import get_audit_log, get_now, get_session
from app.main import app
from tests.conftest import ADMIN, FROZEN_NOW, ORG, OTHER, OWNER


@pytest.fixture()
def client(session):
    audit = RecordingAuditLog()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_now] = lambda: FROZEN_NOW
    app.dependency_overrides[get_audit_log] = lambda: audit
    with TestClient(app) as test_client:
        yield test_client, audit
    app.dependency_overrides.clear()


def headers(user: str = OWNER, role: str = "member", org: str = ORG) -> dict[str, str]:
    return {"X-User-Id": user, "X-Org-Id": org, "X-Role": role}


def test_health(client):
    response = client[0].get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_confirm_review_returns_the_new_due_date(client, make_document):
    http, audit = client
    document = make_document(next_review_at=FROZEN_NOW)

    response = http.post(
        "/api/kb/documents/" + document.id + "/review",
        json={"action": "confirm", "reason": "still valid"},
        headers=headers(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "published"
    assert body["review_cycle_days"] == 90
    assert body["document_id"] == document.id
    assert datetime.fromisoformat(body["next_review_at"].replace("Z", "+00:00")) == FROZEN_NOW + timedelta(days=90)
    assert len(audit.events) == 1


def test_offline_without_reason_returns_422(client, make_document):
    http, audit = client
    document = make_document(next_review_at=FROZEN_NOW)

    response = http.post(
        "/api/kb/documents/" + document.id + "/review",
        json={"action": "offline"},
        headers=headers(),
    )

    assert response.status_code == 422
    assert "reason" in response.json()["detail"]
    assert audit.events == []


def test_non_owner_member_returns_403(client, make_document):
    http, audit = client
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)

    response = http.post(
        "/api/kb/documents/" + document.id + "/review",
        json={"action": "confirm"},
        headers=headers(user=OTHER),
    )

    assert response.status_code == 403
    assert audit.events == []


def test_kb_admin_can_review_other_owners_documents(client, make_document):
    http, _ = client
    document = make_document(owner="user-someone-else", next_review_at=FROZEN_NOW)

    response = http.post(
        "/api/kb/documents/" + document.id + "/review",
        json={"action": "update", "reason": "new template released"},
        headers=headers(user=ADMIN, role="kb_admin"),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "update_required"


def test_invalid_action_is_rejected(client, make_document):
    http, _ = client
    document = make_document(next_review_at=FROZEN_NOW)

    response = http.post(
        "/api/kb/documents/" + document.id + "/review",
        json={"action": "archive"},
        headers=headers(),
    )

    assert response.status_code == 422


def test_missing_stub_identity_returns_401(client):
    http, _ = client
    response = http.get("/api/kb/reviews/overdue")
    assert response.status_code == 401


def test_overdue_list_requires_admin_and_supports_filters(client, make_document):
    http, _ = client
    make_document(category="policy", owner=OWNER, next_review_at=FROZEN_NOW - timedelta(days=1))
    make_document(category="sop", owner="user-second-owner", next_review_at=FROZEN_NOW - timedelta(days=4))

    forbidden = http.get("/api/kb/reviews/overdue", headers=headers())
    assert forbidden.status_code == 403

    response = http.get("/api/kb/reviews/overdue", headers=headers(user=ADMIN, role="kb_admin"))
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["items"][1]["days_overdue"] == 1

    filtered = http.get(
        "/api/kb/reviews/overdue",
        params={"owner_id": OWNER},
        headers=headers(user=ADMIN, role="kb_admin"),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1


def test_unknown_document_returns_404(client):
    http, _ = client
    response = http.post(
        "/api/kb/documents/00000000-0000-4000-8000-000000000000/review",
        json={"action": "confirm"},
        headers=headers(),
    )
    assert response.status_code == 404
