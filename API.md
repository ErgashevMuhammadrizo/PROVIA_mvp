# HTTP interfaces

Django session authentication protects workspace routes. Send the CSRF token with every POST. All private project routes check ownership. Admin routes require an active superuser. Existing URLs under `/workspace/` and `/control/` remain supported.

| Method | Path | Result |
| --- | --- | --- |
| GET, POST | `/login/` | Username and password login |
| GET, POST | `/register/` | Telegram registration entry |
| GET | `/app/projects/` | Owner-scoped list with `q`, `sort`, `kind`, `archived`, and `page` filters |
| GET, POST | `/app/create/<kind>/` | Generation form, with `request_id` used for idempotent creation |
| GET | `/app/projects/<uuid>/` | Current project and result |
| GET | `/workspace/works/<uuid>/status/` | Job state, numeric progress, and localized label |
| POST | `/workspace/works/<uuid>/action/` | `cancel`, `retry`, `archive`, or `restore`; a redirect with status feedback |
| GET, POST | `/app/projects/<uuid>/edit/<index>/` | Edit a section or slide using URL-encoded fields and a hidden revision; stale writes return 409 |
| GET, POST | `/app/projects/<uuid>/practice/` | Quiz form and scored response |
| GET | `/app/sources/`, `/app/quality/` | Owner-scoped reference library and structural checks |
| GET | `/admin/generations/` | Superuser job list with `state`, `q`, and `page` filters |
| GET | `/workspace/works/<uuid>/docx/` | Ready project attachment, PPTX for presentations and DOCX for other types |
| GET | `/workspace/works/<uuid>/answers/` | Separate quiz or crossword answer key |
| POST | `/language/` | Set `language` and redirect to same-site `next` |

Status response fields are `state`, `progress` (0–100), and `label`. Possible states are `queued`, `running`, `ready`, `failed`, and `cancelled`.

## V3 additions

| Method | Path | Result |
| --- | --- | --- |
| GET | `/templates/<code>/` | Public detail with workspace redirect for signed-in users |
| GET | `/app/templates/<code>/` | Signed-in detail and save or use actions |
| GET | `/templates/<code>/preview/<language>/<index>/<width>.webp` | Public image with ETag; 320, 768, or 1200 px width |
| GET | `/templates/<code>/sample/?kind=<kind>` | Office sample for the requested supported document kind |
| GET, POST | `/app/projects/<uuid>/versions/` | Owner-only version list and revision-checked restore |
