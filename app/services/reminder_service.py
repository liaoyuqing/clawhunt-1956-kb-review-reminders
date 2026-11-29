"""Daily scan that reminds document owners 14 and 3 days before review.

The scan works on UTC calendar dates. A reminder is identified by
(document, due instant, milestone), so re-running the scan on the same day
never sends a duplicate, while a confirmed review that moves the due date
opens a fresh reminder cycle.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import ensure_utc, utcnow
from app.models import STATUS_PUBLISHED, Document, ReviewReminder
from app.notify import NotifierPort, ReminderMessage

DEFAULT_MILESTONES = (14, 3)


@dataclass
class ScanReport:
    scan_date: date
    milestones: tuple[int, ...]
    scanned_documents: int
    reminders_created: int
    duplicates_skipped: int
    notifications: list[dict]

    def as_dict(self) -> dict:
        return {
            "scan_date": self.scan_date.isoformat(),
            "milestones": list(self.milestones),
            "scanned_documents": self.scanned_documents,
            "reminders_created": self.reminders_created,
            "duplicates_skipped": self.duplicates_skipped,
            "notifications": self.notifications,
        }


def scan_review_reminders(
    *,
    session: Session,
    notifier: NotifierPort,
    scan_at: datetime | None = None,
    milestones: tuple[int, ...] = DEFAULT_MILESTONES,
) -> ScanReport:
    moment = ensure_utc(scan_at) if scan_at is not None else utcnow()
    scan_date = moment.date()
    targets = {scan_date + timedelta(days=days): days for days in milestones}

    documents = session.scalars(
        select(Document).where(
            Document.status == STATUS_PUBLISHED,
            Document.next_review_at.is_not(None),
            Document.deleted_at.is_(None),
        )
    ).all()

    pending: list[tuple[Document, ReviewReminder]] = []
    duplicates = 0

    for document in documents:
        due_at = document.next_review_at
        if due_at is None:
            continue
        milestone = targets.get(ensure_utc(due_at).date())
        if milestone is None:
            continue

        already_sent = session.scalar(
            select(ReviewReminder.id).where(
                ReviewReminder.document_id == document.id,
                ReviewReminder.review_due_at == due_at,
                ReviewReminder.milestone_days == milestone,
            )
        )
        if already_sent is not None:
            duplicates += 1
            continue

        reminder = ReviewReminder(
            org_id=document.org_id,
            document_id=document.id,
            owner_id=document.owner_id,
            milestone_days=milestone,
            review_due_at=due_at,
            scan_date=scan_date,
        )
        try:
            with session.begin_nested():
                session.add(reminder)
                session.flush()
        except IntegrityError:
            duplicates += 1
            continue
        pending.append((document, reminder))

    session.commit()

    notifications: list[dict] = []
    for document, reminder in pending:
        message = ReminderMessage(
            document_id=document.id,
            document_title=document.title,
            owner_id=document.owner_id,
            org_id=document.org_id,
            milestone_days=reminder.milestone_days,
            review_due_at=ensure_utc(reminder.review_due_at),
            scan_date=scan_date,
        )
        notifier.send(message)
        notifications.append(message.as_dict())

    return ScanReport(
        scan_date=scan_date,
        milestones=tuple(milestones),
        scanned_documents=len(documents),
        reminders_created=len(pending),
        duplicates_skipped=duplicates,
        notifications=notifications,
    )
