# Project status

## Implemented

- Django public pages, personal workspace, and superuser console with a generation queue view.
- Five generation paths with persisted progress, retry, cancellation, and owner isolation. Historical diploma work is supported and new diploma generation is paused.
- DOCX and editable PPTX exports. Tests and crosswords offer separate answer files.
- Section and slide text editing with preserved citation IDs, conflict detection, and restorable version history. Private quiz practice and interactive crossword checking.
- 36 typed export-backed layouts (16 presentations, 8 reports, 6 independent assignments, 3 tests, 3 crosswords). Existing plan prices and template records are database-managed.
- Telegram-assisted signup, username/password login, and manually reviewed Telegram receipts.
- Three locales for the updated public pages and workflow strings.
- Office-derived WebP previews, five water-cycle showcase samples, browser screenshots from a synthetic database, and a workspace search palette.

## Verification

The Django test suite exercises owner-scoped source and quality views, generation, source output validation, permissions, exports, all 36 template samples in three language settings, Telegram flows with mocked transport, cancellations, editing conflicts, and scoring. Provider requests in tests are simulated. Compose syntax and JavaScript syntax checks run locally.

Chrome screenshots were captured for static snapshots of Django responses with synthetic local data. See [TEST_REPORT.md](TEST_REPORT.md) for coverage. Live browser journeys, Lighthouse, full accessibility checks, live payment, and Docker runtime verification are pending. V3 migrations were applied to a restored copy of the existing SQLite database.

## Configuration and remaining scope

- Live generation requires a Gemini, OpenAI, or Anthropic credential. Telegram verification and receipt processing require a configured bot and reviewer.
- Email OTP registration and recovery, OAuth, MFA, per-device session management, and a shared production login-rate-limit backend are outstanding.
- The seeded layouts have the requested type counts and use a limited set of rendering patterns. The larger topic library, nature photography, advanced slide layouts, personal template builder, moderation, drag-and-drop canvas, and rich-text editor are outstanding.
- Generation still needs the multi-step wizard, resumable drafts, a new diploma creation flow, richer document export formats, persisted practice attempts, and shared quizzes.
- Current research integrates Crossref and Wikipedia. Broader research providers, citation formats, quality reports, and Antiplag report import are outstanding.
- Merchant payment adapters, payment ledgers and webhooks, object storage, expanded subscriptions, CMS, delegated administration, and full enterprise analytics are outstanding.
- Full three-language coverage, browser QA, and production acceptance remain pending.
