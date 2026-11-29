"""Run one review-reminder scan.

Example:
    python -m app.tasks.daily_scan --json
    python -m app.tasks.daily_scan --now 2026-03-10T09:00:00Z --json
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

from app.clock import ensure_utc
from app.db import SessionLocal
from app.notify import LoggingNotifier
from app.services.reminder_service import scan_review_reminders


def _parse_now(value: str | None) -> datetime | None:
    if not value:
        return None
    return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send KB review reminders for one scan day.")
    parser.add_argument("--now", help="Frozen scan instant in ISO-8601; defaults to current UTC time.")
    parser.add_argument("--json", action="store_true", help="Print the scan report as JSON.")
    args = parser.parse_args(argv)

    with SessionLocal() as session:
        report = scan_review_reminders(
            session=session,
            notifier=LoggingNotifier(),
            scan_at=_parse_now(args.now),
        )

    payload = report.as_dict()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(
            "scan_date="
            + payload["scan_date"]
            + " scanned="
            + str(payload["scanned_documents"])
            + " created="
            + str(payload["reminders_created"])
            + " duplicates="
            + str(payload["duplicates_skipped"])
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
