"""Capture per-category confirm rotation evidence (AC2).

Run from the repository root:
    python scripts/capture_cycle_evidence.py
Writes docs/checks/confirm-cycle-evidence.json and prints PASS/FAIL lines.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402,F401
from app.audit import RecordingAuditLog  # noqa: E402
from app.db import Base  # noqa: E402
from app.models import Document, DocumentCategory  # noqa: E402
from app.principal import Principal  # noqa: E402
from app.services.review_service import review_document  # noqa: E402

FROZEN_NOW = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
ORG = "org-demo"
OWNER = "user-owner"
CATEGORIES = (
    ("policy", "Policies", 365),
    ("process", "Processes", 180),
    ("sop", "SOP", 90),
    ("faq", "FAQ", 30),
)


def main() -> int:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    session: Session = factory()
    principal = Principal(user_id=OWNER, role="member", org_id=ORG)

    rows: list[dict] = []
    checks: list[dict] = []
    for code, name, days in CATEGORIES:
        category_days = days
        category = DocumentCategory(
            org_id=ORG,
            code=code,
            name=name,
            review_cycle_days=category_days,
            created_by=OWNER,
        )
        session.add(category)
        session.flush()
        previous = FROZEN_NOW - timedelta(days=3)
        document = Document(
            org_id=ORG,
            site_id="site-demo",
            title=name + " document",
            category_id=category.id,
            owner_id=OWNER,
            status="published",
            next_review_at=previous,
            created_by=OWNER,
        )
        session.add(document)
        session.flush()

        outcome = review_document(
            session=session,
            principal=principal,
            document_id=document.id,
            action="confirm",
            reason="reviewed",
            audit_log=RecordingAuditLog(),
            now=FROZEN_NOW,
        )
        expected = FROZEN_NOW + timedelta(days=category_days)
        passed = outcome.next_review_at == expected and outcome.review_cycle_days == category_days
        rows.append(
            {
                "category_code": code,
                "review_cycle_days": category_days,
                "previous_next_review_at": previous.isoformat(),
                "reviewed_at": FROZEN_NOW.isoformat(),
                "expected_next_review_at": expected.isoformat(),
                "actual_next_review_at": outcome.next_review_at.isoformat() if outcome.next_review_at else None,
                "actual_cycle_days": outcome.review_cycle_days,
                "passed": passed,
            }
        )
        checks.append(
            {
                "name": "cycle_" + code,
                "expected": expected.isoformat(),
                "actual": outcome.next_review_at.isoformat() if outcome.next_review_at else None,
                "passed": passed,
            }
        )

    distinct = {row["expected_next_review_at"] for row in rows}
    checks.append(
        {
            "name": "four_distinct_next_review_dates",
            "expected": 4,
            "actual": len(distinct),
            "passed": len(distinct) == 4,
        }
    )

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "frozen_now": FROZEN_NOW.isoformat(),
        "rows": rows,
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for check in checks if check["passed"]),
            "failed": sum(1 for check in checks if not check["passed"]),
        },
    }
    target = ROOT / "docs" / "checks" / "confirm-cycle-evidence.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")

    for row in rows:
        print(
            "category="
            + row["category_code"]
            + " cycle_days="
            + str(row["review_cycle_days"])
            + " next_review_at="
            + str(row["actual_next_review_at"])
            + " passed="
            + str(row["passed"])
        )
    summary = output["summary"]
    print("summary passed=" + str(summary["passed"]) + "/" + str(summary["total"]))
    print("evidence=" + str(target))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
