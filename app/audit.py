"""Audit port plus a local stand-in for the S2-AUDIT service.

The production adapter writes into the shared audit table; tests inject
RecordingAuditLog and assert that every review produced exactly one event.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import Session

from app.clock import utcnow
from app.models import AuditLog, new_id


@dataclass(frozen=True)
class AuditEvent:
    org_id: str
    actor_id: str
    actor_role: str
    action: str
    entity_type: str
    entity_id: str
    before: dict[str, Any]
    after: dict[str, Any]
    reason: str | None = None


class AuditLogPort(Protocol):
    def record(self, event: AuditEvent) -> str: ...


class SqlAuditLog:
    """S2-AUDIT stand-in: flushes one audit row inside the caller's transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, event: AuditEvent) -> str:
        row = AuditLog(
            id=new_id(),
            org_id=event.org_id,
            actor_id=event.actor_id,
            actor_role=event.actor_role,
            action=event.action,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            before_state=event.before,
            after_state=event.after,
            reason=event.reason,
            created_at=utcnow(),
        )
        self._session.add(row)
        self._session.flush()
        return row.id


class RecordingAuditLog:
    """Test stub that records events in memory."""

    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.ids: list[str] = []

    def record(self, event: AuditEvent) -> str:
        audit_id = "audit-" + str(len(self.events) + 1)
        self.events.append(event)
        self.ids.append(audit_id)
        return audit_id
