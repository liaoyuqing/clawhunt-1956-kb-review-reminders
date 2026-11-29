"""Runtime configuration, read only from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_DATABASE_URL = "sqlite+pysqlite:///./kb_review_dev.db"


def _milestones_from_env() -> tuple[int, ...]:
    raw = os.getenv("KB_REVIEW_REMINDER_MILESTONES", "14,3")
    values = sorted({int(part) for part in raw.split(",") if part.strip()}, reverse=True)
    if not values:
        raise ValueError("KB_REVIEW_REMINDER_MILESTONES must contain at least one day offset")
    return tuple(values)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    )
    reminder_milestones: tuple[int, ...] = field(default_factory=_milestones_from_env)
