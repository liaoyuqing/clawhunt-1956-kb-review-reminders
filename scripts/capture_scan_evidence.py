"""Capture frozen-time evidence for the daily reminder scan.

Run from the repository root:
    python scripts/capture_scan_evidence.py
Writes docs/checks/reminder-scan-evidence.json and prints PASS/FAIL lines.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import models  # noqa: E402,F401
from app.db import Base  # noqa: E402
from app.models import Document, DocumentCategory  # noqa: E402
from app.notify import RecordingNotifier  # noqa: E402
from app.services.reminder_service import scan_review_reminders  # noqa: E402

ORG = "org-demo"
OWNER = "user-owner"
ADMIN = "user-kb-admin"
CAT_SOP = "aaaaaaaa-0000-4000-8000-000000000001"
DOC_ID = "bbbbbbbb-0000-4000-8000-000000000010"
DUE_AT = datetime(2026, 3, 24, 9, 0, tzinfo=timezone.utc)

RUNS = [
    ("2026-03-09T09:00:00Z", 0, "day before the 14-day milestone"),
    ("2026-03-10T09:00:00Z", 1, "exactly 14 days before the due date"),
    ("2026-03-10T18:30:00Z", 0, "same day, second run"),
    ("2026-03-11T09:00:00Z", 0, "one day after the 14-day milestone"),
    ("2026-03-21T09:00:00Z", 1, "exactly 3 days before the due date"),
    ("2026-03-21T23:59:59Z", 0, "same day, second run"),
    ("2026-03-24T09:00:00Z", 0, "due date itself"),
]


def iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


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
    session.add(
        DocumentCategory(
            id=CAT_SOP,
            org_id=ORG,
            code="sop",
            name="SOP",
            review_cycle_days=90,
            created_by=ADMIN,
        )
    )
    session.add(
        Document(
            id=DOC_ID,
            org_id=ORG,
            site_id="site-demo",
            title="Refund handling SOP",
            category_id=CAT_SOP,
            owner_id=OWNER,
            status="published",
            next_review_at=DUE_AT,
            created_by=OWNER,
        )
    )
    session.commit()

    notifier = RecordingNotifier()
    steps: list[dict] = []
    checks: list[dict] = []

    for index, (moment_text, expected_new, note) in enumerate(RUNS, start=1):
        report = scan_review_reminders(
            session=session,
            notifier=notifier,
            scan_at=iso(moment_text),
            milestones=(14, 3),
        )
        steps.append(
            {
                "step": index,
                "scan_at": moment_text,
                "note": note,
                "expected_new_reminders": expected_new,
                "reminders_created": report.reminders_created,
                "duplicates_skipped": report.duplicates_skipped,
                "cumulative_notifications": len(notifier.messages),
                "milestones_sent": [message.milestone_days for message in notifier.messages],
                "notification_owner_ids": sorted({message.owner_id for message in notifier.messages}),
            }
        )
        checks.append(
            {
                "name": "step_" + str(index) + "_created",
                "expected": expected_new,
                "actual": report.reminders_created,
                "passed": report.reminders_created == expected_new,
            }
        )

    checks.append(
        {
            "name": "final_notification_count",
            "expected": 2,
            "actual": len(notifier.messages),
            "passed": len(notifier.messages) == 2,
        }
    )
    checks.append(
        {
            "name": "final_milestones",
            "expected": [14, 3],
            "actual": [message.milestone_days for message in notifier.messages],
            "passed": [message.milestone_days for message in notifier.messages] == [14, 3],
        }
    )
    checks.append(
        {
            "name": "all_reminders_to_the_owner",
            "expected": [OWNER],
            "actual": sorted({message.owner_id for message in notifier.messages}),
            "passed": sorted({message.owner_id for message in notifier.messages}) == [OWNER],
        }
    )

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "document": {"id": DOC_ID, "due_at": DUE_AT.isoformat(), "owner_id": OWNER},
        "steps": steps,
        "checks": checks,
        "summary": {
            "total": len(checks),
            "passed": sum(1 for check in checks if check["passed"]),
            "failed": sum(1 for check in checks if not check["passed"]),
        },
    }
    target = ROOT / "docs" / "checks" / "reminder-scan-evidence.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2), encoding="utf-8")

    for step in steps:
        print(
            "step "
            + str(step["step"])
            + " scan_at="
            + step["scan_at"]
            + " created="
            + str(step["reminders_created"])
            + " cumulative="
            + str(step["cumulative_notifications"])
        )
    for check in checks:
        print(
            ("PASS" if check["passed"] else "FAIL")
            + " "
            + check["name"]
            + " expected="
            + repr(check["expected"])
            + " actual="
            + repr(check["actual"])
        )
    summary = output["summary"]
    print("summary passed=" + str(summary["passed"]) + "/" + str(summary["total"]))
    print("evidence=" + str(target))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
