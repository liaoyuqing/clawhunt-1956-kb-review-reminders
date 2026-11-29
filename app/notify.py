"""Notification port for review reminders.

The real product sends an in-app notification; this service only depends on the
port. LoggingNotifier is the runnable default and RecordingNotifier is the test
stub that captures recipients for assertions.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Callable, Protocol

from app.clock import ensure_utc


@dataclass(frozen=True)
class ReminderMessage:
    document_id: str
    document_title: str
    owner_id: str
    org_id: str
    milestone_days: int
    review_due_at: datetime
    scan_date: date

    def as_dict(self) -> dict:
        payload = asdict(self)
        payload["review_due_at"] = ensure_utc(self.review_due_at).isoformat()
        payload["scan_date"] = self.scan_date.isoformat()
        return payload


class NotifierPort(Protocol):
    def send(self, message: ReminderMessage) -> None: ...


class LoggingNotifier:
    """Default notifier: emits one JSON line per reminder."""

    def __init__(self, sink: Callable[[str], None] | None = None) -> None:
        self._sink = sink or (lambda line: print(line, flush=True))

    def send(self, message: ReminderMessage) -> None:
        self._sink(json.dumps(message.as_dict(), ensure_ascii=False, sort_keys=True))


class RecordingNotifier:
    """Test stub that keeps every reminder for assertions."""

    def __init__(self) -> None:
        self.messages: list[ReminderMessage] = []

    def send(self, message: ReminderMessage) -> None:
        self.messages.append(message)
