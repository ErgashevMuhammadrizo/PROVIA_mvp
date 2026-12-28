# PROVIA architecture

PROVIA uses server-rendered Django views and templates. The web process serves public pages, the authenticated workspace, and the superuser console. Project lookups bind the project UUID to the authenticated user. PostgreSQL is the Compose database. Local development can use SQLite.

| Module | Responsibility |
| --- | --- |
| `views.py`, `account.py`, `control.py` | Public pages, credential sessions, owner-scoped workspace, superuser console |
| `services.py`, `bot.py` | Telegram contact verification, subscriptions, manual receipt review, usage allowance |
| `academic.py`, `research.py`, `ai.py` | Source lookup, structured output validation, citations, provider requests, durable generation |
| `editing.py` | Per-slide and per-section edits with stale-write detection and citation retention |
| `exports.py`, `documents.py`, `crosswords.py` | Editable PPTX/DOCX renderers and deterministic crossword placement |
| `strings.txt`, `i18n.py` | Uzbek, Russian, and English interface strings |

## Generation

Web requests validate input and queue a database row. The worker claims a lease, persists progress, and checks the lease before publishing. Cancelling a queued or running job clears its lease and releases its quota. An in-flight provider request can still incur a charge. The worker cannot publish its result after cancellation. Retry reuses the project and reserves allowance again.

Reports and independent assignments share the document structure and DOCX renderer. Independent assignments use a practical-case-oriented generation prompt. A project stores a template snapshot, so catalog edits do not change existing exports. The current migrations seed 36 layouts and classify them by primary document type. Existing projects keep their original layout snapshots. An edit or restore stores the previous content in a project-owned version row inside the same transaction.

## Data compatibility

Migrations 0005 and 0006 extend the job status choices and add layouts by slug. Existing layout records take precedence on slug collisions. The layout seed is retained on migration reversal to preserve subsequent user and admin activity. Historical diploma work remains available to its owner.

## Public document previews

`showcase.py` builds a local sample whose Office file is exported by the same renderer used for projects. `previews.py` reads the resulting PPTX or DOCX and rasterizes the supported text, shapes, paragraph borders, page breaks, and crossword grid to WebP. Repeated requests reuse the cache. Rasterization supports the subset of Office formatting emitted by PROVIA. Pagination and font metrics can differ from Microsoft Office. Public preview URLs accept active catalog slugs and supported languages, sizes, and page indices. They do not access user projects.

The optional `LEGACY_DIPLOMA_WORKER_ENABLED` deployment flag controls processing and retry of historical diploma jobs. It defaults to zero. New diploma submissions remain closed.
