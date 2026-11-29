"""FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI

from app.api import documents, reviews

app = FastAPI(
    title="KB Review Reminders",
    version="1.0.0",
    description="Document review reminders, review decisions and the overdue review list.",
)
app.include_router(documents.router)
app.include_router(reviews.router)


@app.get("/healthz", tags=["ops"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}
