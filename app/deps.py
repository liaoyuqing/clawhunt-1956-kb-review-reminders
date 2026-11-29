"""FastAPI dependencies: session, stub principal, clock, audit and notifier."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Iterator

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.audit import AuditLogPort, SqlAuditLog
from app.clock import utcnow
from app.db import SessionLocal
from app.notify import LoggingNotifier, NotifierPort
from app.principal import Principal


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_principal(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
    x_role: Annotated[str | None, Header(alias="X-Role")] = None,
) -> Principal:
    if not x_user_id or not x_org_id:
        raise HTTPException(
            status_code=401,
            detail="X-User-Id and X-Org-Id headers are required (stub auth adapter)",
        )
    role = (x_role or "member").strip() or "member"
    return Principal(user_id=x_user_id.strip(), role=role, org_id=x_org_id.strip())


def get_now() -> datetime:
    return utcnow()


def get_audit_log(session: Annotated[Session, Depends(get_session)]) -> AuditLogPort:
    return SqlAuditLog(session)


def get_notifier() -> NotifierPort:
    return LoggingNotifier()


__all__ = [
    "Principal",
    "get_audit_log",
    "get_now",
    "get_notifier",
    "get_principal",
    "get_session",
]
