"""Pydantic request and response models."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["confirm", "update", "offline"]
    reason: str | None = Field(default=None, max_length=2000)


class ReviewResponse(BaseModel):
    document_id: str
    action: str
    status: str
    previous_next_review_at: datetime | None = None
    next_review_at: datetime | None = None
    review_cycle_days: int | None = None
    audit_id: str


class OverdueItem(BaseModel):
    document_id: str
    title: str
    owner_id: str
    category_code: str
    category_name: str
    next_review_at: datetime
    days_overdue: int
    status: str


class OverdueResponse(BaseModel):
    total: int
    items: list[OverdueItem]
