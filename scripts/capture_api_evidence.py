"""Capture HTTP evidence for the review and overdue endpoints.

Run from the repository root:
    python scripts/capture_api_evidence.py
Writes docs/checks/api-evidence.json and prints PASS/FAIL lines.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402,F401
from app.audit import RecordingAuditLog  # noqa: E402
from app.db import Base  # noqa: E402
from app.deps import get_audit_log, get_now, get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Document, DocumentCategory  # noqa: E402

FROZEN_NOW = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
ORG = "org-demo"
OWNER = "user-owner"
ADMIN = "user-kb-admin"
OTHER = "user-other"
STRANGER = "user-someone-else"

CAT_SOP = "aaaaaaaa-0000-4000-8000-000000000001"
CAT_POLICY = "aaaaaaaa-0000-4000-8000-000000000002"
DOC_CONFIRM = "bbbbbbbb-0000-4000-8000-000000000001"
DOC_OFFLINE = "bbbbbbbb-0000-4000-8000-000000000002"
DOC_OVERDUE = "bbbbbbbb-0000-4000-8000-000000000003"
DOC_STRANGER = "bbbbbbbb-0000-4000-8000-000000000004"
DOC_OTHER_ORG = "bbbbbbbb-0000-4000-8000-000000000005"


def iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def build_session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    return factory()


def seed(session: Session) -> None:
    session.add_all(
        [
            DocumentCategory(
                id=CAT_SOP,
                org_id=ORG,
                code="sop",
                name="SOP",
                review_cycle_days=90,
                created_by=ADMIN,
            ),
            DocumentCategory(
                id=CAT_POLICY,
                org_id=ORG,
                code="policy",
                name="Policies",
                review_cycle_days=365,
                created_by=ADMIN,
            ),
        ]
    )
    documents = [
        (DOC_CONFIRM, CAT_SOP, OWNER, "2026-03-09T09:00:00+00:00", "published", ORG, "Member onboarding SOP"),
        (DOC_OFFLINE, CAT_POLICY, OWNER, "2026-03-04T09:00:00+00:00", "published", ORG, "Retired meeting policy"),
        (DOC_OVERDUE, CAT_POLICY, OWNER, "2026-03-01T09:00:00+00:00", "published", ORG, "Expense policy"),
        (DOC_STRANGER, CAT_SOP, STRANGER, "2026-03-02T09:00:00+00:00", "published", ORG, "Partner SOP"),
        (DOC_OTHER_ORG, CAT_POLICY, OWNER, "2026-02-01T09:00:00+00:00", "published", "org-other", "Other org policy"),
    ]
    for doc_id, category_id, owner, due, status, org, title in documents:
        session.add(
            Document(
                id=doc_id,
                org_id=org,
                site_id="site-demo",
                title=title,
                category_id=category_id,
                owner_id=owner,
                status=status,
                next_review_at=iso(due),
                created_by=owner,
            )
        )
    session.commit()


def headers(user: str, role: str, org: str = ORG) -> dict[str, str]:
    return {"X-User-Id": user, "X-Org-Id": org, "X-Role": role}


def main() -> int:
    session = build_session()
    seed(session)
    audit = RecordingAuditLog()
    app.dependency_overrides[get_session] = lambda: session
    app.dependency_overrides[get_now] = lambda: FROZEN_NOW
    app.dependency_overrides[get_audit_log] = lambda: audit

    cases: list[dict] = []
    checks: list[dict] = []

    def record(name: str, method: str, path: str, response) -> dict:
        try:
            body = response.json()
        except ValueError:
            body = {"raw": response.text}
        entry = {
            "name": name,
            "method": method,
            "path": path,
            "status_code": response.status_code,
            "body": body,
        }
        cases.append(entry)
        return entry

    def expect(name: str, expected, actual) -> None:
        checks.append({"name": name, "expected": expected, "actual": actual, "passed": expected == actual})

    with TestClient(app) as client:
        health = client.get("/healthz")
        record("health", "GET", "/healthz", health)

        confirm = client.post(
            "/api/kb/documents/" + DOC_CONFIRM + "/review",
            json={"action": "confirm", "reason": "content still accurate"},
            headers=headers(OWNER, "member"),
        )
        confirm_entry = record("confirm_owner", "POST", "/api/kb/documents/{id}/review", confirm)
        confirm_body = confirm_entry["body"]
        expect("confirm_status", 200, confirm.status_code)
        expect("confirm_new_status", "published", confirm_body.get("status"))
        expect("confirm_cycle_days", 90, confirm_body.get("review_cycle_days"))
        expect("confirm_audit_events_after_confirm", 1, len(audit.events))

        forbidden = client.post(
            "/api/kb/documents/" + DOC_STRANGER + "/review",
            json={"action": "confirm"},
            headers=headers(OTHER, "member"),
        )
        record("confirm_non_owner", "POST", "/api/kb/documents/{id}/review", forbidden)
        expect("non_owner_status", 403, forbidden.status_code)

        missing_reason = client.post(
            "/api/kb/documents/" + DOC_OFFLINE + "/review",
            json={"action": "offline"},
            headers=headers(OWNER, "member"),
        )
        record("offline_without_reason", "POST", "/api/kb/documents/{id}/review", missing_reason)
        expect("offline_without_reason_status", 422, missing_reason.status_code)
        expect("offline_without_reason_audit_events", 1, len(audit.events))

        offline = client.post(
            "/api/kb/documents/" + DOC_OFFLINE + "/review",
            json={"action": "offline", "reason": "replaced by the 2026 policy set"},
            headers=headers(OWNER, "member"),
        )
        offline_entry = record("offline_with_reason", "POST", "/api/kb/documents/{id}/review", offline)
        expect("offline_with_reason_status", 200, offline.status_code)
        expect("offline_new_status", "offline", offline_entry["body"].get("status"))
        expect("offline_audit_events_after_offline", 2, len(audit.events))

        update = client.post(
            "/api/kb/documents/" + DOC_STRANGER + "/review",
            json={"action": "update", "reason": "new partner terms"},
            headers=headers(ADMIN, "kb_admin"),
        )
        update_entry = record("update_by_admin", "POST", "/api/kb/documents/{id}/review", update)
        expect("update_by_admin_status", 200, update.status_code)
        expect("update_new_status", "update_required", update_entry["body"].get("status"))
        expect("total_audit_events", 3, len(audit.events))

        overdue = client.get("/api/kb/reviews/overdue", headers=headers(ADMIN, "kb_admin"))
        overdue_entry = record("overdue_admin", "GET", "/api/kb/reviews/overdue", overdue)
        overdue_body = overdue_entry["body"]
        expect("overdue_status", 200, overdue.status_code)
        expect("overdue_total", 1, overdue_body.get("total"))
        expect(
            "overdue_first_document",
            DOC_OVERDUE,
            overdue_body["items"][0]["document_id"] if overdue_body.get("items") else None,
        )
        expect(
            "overdue_days",
            9,
            overdue_body["items"][0]["days_overdue"] if overdue_body.get("items") else None,
        )

        filtered_owner = client.get(
            "/api/kb/reviews/overdue",
            params={"owner_id": OWNER},
            headers=headers(ADMIN, "kb_admin"),
        )
        filtered_owner_entry = record("overdue_filter_owner", "GET", "/api/kb/reviews/overdue?owner_id=...", filtered_owner)
        expect("overdue_filter_owner_total", 1, filtered_owner_entry["body"].get("total"))

        filtered_category = client.get(
            "/api/kb/reviews/overdue",
            params={"category": "policy"},
            headers=headers(ADMIN, "kb_admin"),
        )
        filtered_category_entry = record("overdue_filter_category", "GET", "/api/kb/reviews/overdue?category=...", filtered_category)
        expect("overdue_filter_category_total", 1, filtered_category_entry["body"].get("total"))

        member_overdue = client.get("/api/kb/reviews/overdue", headers=headers(OWNER, "member"))
        record("overdue_member", "GET", "/api/kb/reviews/overdue", member_overdue)
        expect("overdue_member_status", 403, member_overdue.status_code)

        no_headers = client.get("/api/kb/reviews/overdue")
        record("overdue_without_identity", "GET", "/api/kb/reviews/overdue", no_headers)
        expect("overdue_without_identity_status", 401, no_headers.status_code)

        bad_action = client.post(
            "/api/kb/documents/" + DOC_CONFIRM + "/review",
            json={"action": "archive"},
            headers=headers(OWNER, "member"),
        )
        record("invalid_action", "POST", "/api/kb/documents/{id}/review", bad_action)
        expect("invalid_action_status", 422, bad_action.status_code)

        unknown = client.post(
            "/api/kb/documents/cccccccc-0000-4000-8000-000000000000/review",
            json={"action": "confirm"},
            headers=headers(OWNER, "member"),
        )
        record("unknown_document", "POST", "/api/kb/documents/{id}/review", unknown)
        expect("unknown_document_status", 404, unknown.status_code)

    app.dependency_overrides.clear()

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "frozen_now": FROZEN_NOW.isoformat(),
        "org_id": ORG,
        "cases": cases,
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for check in checks if check["passed"]),
            "failed": sum(1 for check in checks if not check["passed"]),
        },
    }
    target = ROOT / "docs" / "checks" / "api-evidence.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")

    for check in checks:
        status = "PASS" if check["passed"] else "FAIL"
        print(status + " " + check["name"] + " expected=" + repr(check["expected"]) + " actual=" + repr(check["actual"]))
    summary = output["summary"]
    print("summary passed=" + str(summary["passed"]) + "/" + str(summary["total"]))
    print("evidence=" + str(target))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
