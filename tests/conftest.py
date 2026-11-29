from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (register all mappers)
from app.db import Base
from app.models import Document, DocumentCategory
from app.principal import Principal

FROZEN_NOW = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)
ORG = "org-demo"
OTHER_ORG = "org-other"
OWNER = "user-owner"
ADMIN = "user-kb-admin"
OTHER = "user-other"

CATEGORY_SEED = (
    ("policy", "Policies", 365),
    ("process", "Processes", 180),
    ("sop", "SOP", 90),
    ("faq", "FAQ", 30),
)


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def session(engine):
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    with factory() as session:
        yield session


@pytest.fixture()
def categories(session):
    rows: dict[str, DocumentCategory] = {}
    for code, name, days in CATEGORY_SEED:
        row = DocumentCategory(
            org_id=ORG,
            code=code,
            name=name,
            review_cycle_days=days,
            created_by=ADMIN,
        )
        session.add(row)
        rows[code] = row
    session.commit()
    return rows


@pytest.fixture()
def make_document(session, categories):
    counter = {"n": 0}

    def _make(
        *,
        category: str = "sop",
        owner: str = OWNER,
        next_review_at: datetime | None = None,
        status: str = "published",
        title: str | None = None,
        org: str = ORG,
        deleted_at: datetime | None = None,
    ) -> Document:
        counter["n"] += 1
        document = Document(
            org_id=org,
            site_id="site-demo",
            title=title or ("Demo document " + str(counter["n"])),
            category_id=categories[category].id,
            owner_id=owner,
            status=status,
            next_review_at=next_review_at,
            created_by=owner,
            deleted_at=deleted_at,
        )
        session.add(document)
        session.commit()
        return document

    return _make


@pytest.fixture()
def owner_principal() -> Principal:
    return Principal(user_id=OWNER, role="member", org_id=ORG)


@pytest.fixture()
def admin_principal() -> Principal:
    return Principal(user_id=ADMIN, role="kb_admin", org_id=ORG)


@pytest.fixture()
def other_principal() -> Principal:
    return Principal(user_id=OTHER, role="member", org_id=ORG)


@pytest.fixture()
def other_org_admin() -> Principal:
    return Principal(user_id=ADMIN, role="kb_admin", org_id=OTHER_ORG)
