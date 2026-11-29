from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.notify import RecordingNotifier
from app.services.reminder_service import scan_review_reminders


def _at(day: int, hour: int = 9, minute: int = 0, month: int = 3) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=timezone.utc)


def scan(session, notifier, moment, milestones=(14, 3)):
    return scan_review_reminders(
        session=session,
        notifier=notifier,
        scan_at=moment,
        milestones=milestones,
    )


def test_reminds_exactly_at_14_and_3_days_and_never_twice(session, make_document):
    document = make_document(next_review_at=_at(24))
    notifier = RecordingNotifier()

    assert scan(session, notifier, _at(9)).reminders_created == 0

    first = scan(session, notifier, _at(10))
    assert first.reminders_created == 1
    assert [message.milestone_days for message in notifier.messages] == [14]
    assert notifier.messages[0].document_id == document.id
    assert notifier.messages[0].owner_id == document.owner_id

    same_day = scan(session, notifier, _at(10, 18, 30))
    assert same_day.reminders_created == 0
    assert same_day.duplicates_skipped == 1
    assert len(notifier.messages) == 1

    for day in range(11, 21):
        assert scan(session, notifier, _at(day)).reminders_created == 0
    assert len(notifier.messages) == 1

    second = scan(session, notifier, _at(21))
    assert second.reminders_created == 1
    assert [message.milestone_days for message in notifier.messages] == [14, 3]
    assert len(notifier.messages) == 2

    same_day_again = scan(session, notifier, _at(21, 23, 59))
    assert same_day_again.reminders_created == 0
    assert same_day_again.duplicates_skipped == 1

    on_due_date = scan(session, notifier, _at(24))
    assert on_due_date.reminders_created == 0
    assert len(notifier.messages) == 2


def test_reminder_window_follows_utc_calendar_dates(session, make_document):
    make_document(next_review_at=datetime(2026, 3, 24, 23, 30, tzinfo=timezone.utc))
    notifier = RecordingNotifier()

    report = scan(session, notifier, datetime(2026, 3, 10, 0, 5, tzinfo=timezone.utc))

    assert report.reminders_created == 1
    assert notifier.messages[0].milestone_days == 14


def test_document_already_inside_three_day_window_gets_only_the_three_day_reminder(
    session, make_document
):
    make_document(next_review_at=_at(13))
    notifier = RecordingNotifier()

    assert scan(session, notifier, _at(10)).reminders_created == 1
    assert [message.milestone_days for message in notifier.messages] == [3]

    assert scan(session, notifier, _at(11)).reminders_created == 0
    assert len(notifier.messages) == 1


def test_documents_outside_the_window_are_not_reminded(session, make_document):
    make_document(next_review_at=_at(25))
    make_document(next_review_at=_at(1))
    make_document(next_review_at=None)
    notifier = RecordingNotifier()

    assert scan(session, notifier, _at(10)).reminders_created == 0
    assert scan(session, notifier, _at(11)).reminders_created == 1
    assert notifier.messages[0].milestone_days == 14


def test_non_published_or_deleted_documents_are_skipped(session, make_document):
    make_document(next_review_at=_at(24), status="offline")
    make_document(next_review_at=_at(24), status="update_required")
    make_document(next_review_at=_at(24), deleted_at=_at(1))
    notifier = RecordingNotifier()

    report = scan(session, notifier, _at(10))

    assert report.scanned_documents == 0
    assert report.reminders_created == 0
    assert notifier.messages == []


def test_confirmed_review_opens_a_new_reminder_cycle(
    session, make_document, owner_principal
):
    from app.audit import RecordingAuditLog
    from app.services.review_service import review_document

    document = make_document(next_review_at=_at(24))
    notifier = RecordingNotifier()
    assert scan(session, notifier, _at(10)).reminders_created == 1

    audit = RecordingAuditLog()
    outcome = review_document(
        session=session,
        principal=owner_principal,
        document_id=document.id,
        action="confirm",
        reason=None,
        audit_log=audit,
        now=_at(10),
    )
    assert outcome.next_review_at == datetime(2026, 6, 8, 9, 0, tzinfo=timezone.utc)

    assert scan(session, notifier, datetime(2026, 5, 25, 9, 0, tzinfo=timezone.utc)).reminders_created == 1
    assert [message.milestone_days for message in notifier.messages] == [14, 14]
    assert notifier.messages[-1].review_due_at == datetime(2026, 6, 8, 9, 0, tzinfo=timezone.utc)
