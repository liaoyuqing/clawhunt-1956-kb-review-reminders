# KB Document Review Reminders

Backend slice for the membership-space knowledge base: a daily reminder scan, the
document review endpoint, the overdue review list, and the tests that prove the
acceptance criteria. Ticket scope: reminders 14 and 3 days before the review
due date (sent once each), review decisions confirm / update / offline, and an
overdue list with owner and category filters. Every review writes one audit
record through the S2-AUDIT port.

Demo data is fictional. No customer names, credentials or personal data are
included.

## Acceptance criteria coverage

| AC | Requirement | Implementation | Automated test | Machine-readable evidence |
| --- | --- | --- | --- | --- |
| AC1 | With frozen time, remind once at 14 days and once at 3 days, never twice | `app/services/reminder_service.py` scans UTC calendar dates, writes one ledger row per (document, due instant, milestone) | `tests/test_reminders_frozen_time.py` (6 tests) | `docs/checks/reminder-scan-evidence.json` |
| AC2 | After confirm, next_review_at moves by the category cycle | `app/services/review_service.py` reads the category review_cycle_days and sets next_review_at = review moment + cycle | `tests/test_confirm_cycle.py` (6 tests, cycles 365 / 180 / 90 / 30) | `docs/checks/confirm-cycle-evidence.json` |
| AC3 | Offline without a reason returns 422; a non-owner caller gets 403 | `app/services/review_service.py` permission and reason validation, mapped to HTTP status by `app/api/documents.py` | `tests/test_permissions_offline.py`, `tests/test_api.py` | `docs/checks/api-evidence.json` |
| AC4 | Each review writes one audit record (stub assertion) | `app/audit.py` AuditLogPort with RecordingAuditLog stub and SqlAuditLog adapter | `tests/test_audit.py` (6 tests) | `docs/checks/api-evidence.json` |

## Stack and layout

Python 3.11+, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2. Production is
PostgreSQL 16 via DATABASE_URL; SQLite is supported for local runs and is what
the test suite uses, with the same models and the same Alembic migration.

```text
app/
  main.py                 FastAPI application
  api/documents.py        POST /api/kb/documents/{id}/review
  api/reviews.py          GET  /api/kb/reviews/overdue
  services/review_service.py     review decisions, permissions, audit event
  services/reminder_service.py   daily 14/3-day scan with idempotent ledger
  services/overdue_service.py    overdue list filters
  audit.py                S2-AUDIT port, SQL adapter, recording stub
  notify.py               notification port, logging and recording adapters
  models.py               documents, categories, reviews, reminders, audit log
  tasks/daily_scan.py     command-line entry point for the daily scan
migrations/               Alembic environment and initial migration
tests/                    pytest suite (45 tests)
scripts/                  demo seed and evidence capture
docs/checks/              generated evidence
```

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
$env:DATABASE_URL = "sqlite+pysqlite:///./kb_review_dev.db"
python -m alembic upgrade head
python scripts/seed_demo.py
python -m uvicorn app.main:app --port 8080
```

Open the interactive docs at the /docs path on the host and port you bound.
The API itself is reachable under /api/kb/ on that same host.

The stub identity adapter reads three headers on every request:
X-User-Id, X-Org-Id and X-Role (member or kb_admin). A missing identity returns
401. The header adapter is a stand-in for the platform authentication ticket and
is isolated in `app/deps.py` (`get_principal`), so it can be replaced without
touching the domain services.

Example review request (prefix the path with your deployment base URL):

```http
POST /api/kb/documents/bbbbbbbb-0000-4000-8000-000000000001/review
X-User-Id: user-owner
X-Org-Id: org-demo
X-Role: member
Content-Type: application/json

{"action": "confirm", "reason": "content still accurate"}
```

```json
{
  "document_id": "bbbbbbbb-0000-4000-8000-000000000001",
  "action": "confirm",
  "status": "published",
  "previous_next_review_at": "2026-03-09T09:00:00Z",
  "next_review_at": "2026-06-08T09:00:00Z",
  "review_cycle_days": 90,
  "audit_id": "audit-1"
}
```

```http
GET /api/kb/reviews/overdue?owner_id=user-owner&category=policy&limit=50
X-User-Id: user-kb-admin
X-Org-Id: org-demo
X-Role: kb_admin
```

## Daily reminder task

```powershell
python -m app.tasks.daily_scan --json
python -m app.tasks.daily_scan --now 2026-03-10T09:00:00Z --json
```

- The scan compares UTC calendar dates: days_left = due date minus scan date.
  A reminder fires exactly when days_left is 14 or 3. Milestones are
  configurable through KB_REVIEW_REMINDER_MILESTONES (default 14,3).
- One ledger row is written per (document_id, review_due_at, milestone_days),
  guarded by a unique constraint. Re-running the same day therefore sends
  nothing new; a confirmed review moves next_review_at and opens a fresh cycle.
- Only published, non-deleted documents with a next_review_at are scanned.
  Offline and update_required documents are excluded because their
  next_review_at is cleared.
- Schedule it once per day (for example at 00:10 UTC) from the platform
  scheduler. Every run is idempotent, so a retry is safe. The notification
  adapter is a port: the default writes one JSON line per reminder, and the
  in-app notification implementation plugs into NotifierPort.

## Review endpoint semantics

`POST /api/kb/documents/{id}/review` with `{"action": ..., "reason": ...}`:

| action | Status after | next_review_at after | Rules |
| --- | --- | --- | --- |
| confirm | published | review moment + category review_cycle_days | owner or kb_admin; reason optional |
| update | update_required | cleared until a new version is uploaded | owner or kb_admin; reason optional |
| offline | offline | cleared | owner or kb_admin; reason required (422 when blank) |

Only the document owner and knowledge-base administrators (X-Role: kb_admin)
may review. Other members receive 403. Documents are scoped by org_id: another
org's document looks like 404. Every successful decision inserts one
kb_document_reviews row and records exactly one audit event with before/after
state.

## Overdue list

`GET /api/kb/reviews/overdue` is restricted to kb_admin. It returns published
documents of the caller's org whose next_review_at is in the past, ordered by
due date ascending. Filters: `owner_id`, `category` (category code), and
`limit` (1..200, default 50). Each item includes document id, title, owner,
category code and name, due instant, days_overdue and status.

## Data model

| Table | Purpose |
| --- | --- |
| kb_document_categories | category code, name and review_cycle_days (seeded 365 / 180 / 90 / 30) |
| kb_documents | org_id, site_id, title, category, owner, status, next_review_at, soft delete |
| kb_document_reviews | one row per review decision with before/after status and due date |
| kb_review_reminders | reminder ledger; unique(document_id, review_due_at, milestone_days) |
| kb_audit_logs | local S2-AUDIT stand-in, one row per recorded review |

Business tables carry id (UUID string), org_id, created_at, created_by,
updated_at and deleted_at; documents also carry site_id.

## Integration points

- Authentication: replace `app.deps.get_principal` with the platform token
  adapter; the rest of the code only depends on the Principal value object.
- Notifications: implement `app.notify.NotifierPort` against the in-app
  notification service. Reminders carry owner_id, document id and milestone.
- S2-AUDIT: replace `app.audit.SqlAuditLog` with the audit client behind the
  same `record(AuditEvent)` signature. The local adapter is a stand-in, not a
  claim that the external service was called.
- New version upload: the update action marks the document update_required and
  clears the due date; the version-upload ticket should set next_review_at when
  the new version is published.
- Category cycles are data, not code: an admin screen edits
  kb_document_categories.review_cycle_days.

## Tests and evidence

```powershell
python -m pytest -q
python scripts/capture_scan_evidence.py
python scripts/capture_api_evidence.py
```

Actual results from this workspace:

| Command | Result | Evidence |
| --- | --- | --- |
| python -m pytest -q | 45 passed, exit code 0 | docs/checks/pytest.log |
| python scripts/capture_scan_evidence.py | 10/10 checks passed | docs/checks/reminder-scan-evidence.json |
| python scripts/capture_api_evidence.py | 23/23 checks passed | docs/checks/api-evidence.json |
| python -m alembic upgrade head | exit code 0 | docs/checks/alembic.log |
| python -m alembic check | No new upgrade operations detected | docs/checks/alembic.log |

The reminder evidence is frozen-time: the document is due at
2026-03-24T09:00:00Z and scans run on 2026-03-09, 2026-03-10 (twice),
2026-03-11, 2026-03-21 (twice) and 2026-03-24. Reminders are created only on
2026-03-10 (14 days) and 2026-03-21 (3 days), for a total of two notifications.

## Limitations

- Authentication and notifications are ports with local stand-ins, as allowed
  by the ticket; no external service was called.
- The test suite runs on SQLite. PostgreSQL compatibility comes from
  SQLAlchemy 2 and the Alembic migration; set DATABASE_URL to the PostgreSQL 16
  instance used by the platform.
- Reminder delivery is at-least-once at the notification boundary: the ledger
  is committed before the notifier call, so a crash between the two steps skips
  a notification rather than duplicating one.
