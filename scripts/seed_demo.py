"""Seed a local demo database with categories and documents.

Run from the repository root after setting DATABASE_URL (or accept the
default SQLite file):
    python scripts/seed_demo.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import Document, DocumentCategory  # noqa: E402

ORG = "org-demo"
ADMIN = "user-kb-admin"
OWNER = "user-owner"
CATEGORIES = (
    ("policy", "Policies", 365),
    ("process", "Processes", 180),
    ("sop", "SOP", 90),
    ("faq", "FAQ", 30),
)


def main() -> int:
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        categories: dict[str, DocumentCategory] = {}
        for code, name, days in CATEGORIES:
            row = session.scalar(
                select(DocumentCategory).where(
                    DocumentCategory.org_id == ORG,
                    DocumentCategory.code == code,
                )
            )
            if row is None:
                row = DocumentCategory(
                    org_id=ORG,
                    code=code,
                    name=name,
                    review_cycle_days=days,
                    created_by=ADMIN,
                )
                session.add(row)
            categories[code] = row
        session.flush()

        demo_documents = (
            ("Member onboarding SOP", "sop", OWNER, now + timedelta(days=14)),
            ("Refund handling SOP", "sop", OWNER, now + timedelta(days=3)),
            ("Expense policy", "policy", OWNER, now - timedelta(days=2)),
            ("Partner FAQ", "faq", "user-second-owner", now - timedelta(days=10)),
        )
        for title, code, owner, due_at in demo_documents:
            exists = session.scalar(
                select(Document).where(Document.org_id == ORG, Document.title == title)
            )
            if exists is None:
                session.add(
                    Document(
                        org_id=ORG,
                        site_id="site-demo",
                        title=title,
                        category_id=categories[code].id,
                        owner_id=owner,
                        status="published",
                        next_review_at=due_at,
                        created_by=owner,
                    )
                )
        session.commit()
        print("seeded org=" + ORG + " categories=" + str(len(categories)) + " documents=" + str(len(demo_documents)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
