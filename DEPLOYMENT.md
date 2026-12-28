# Deployment

## Backup and upgrade

Stop the web, worker, and bot processes before upgrading production. Back up the database and verify a restore in an isolated environment before migrating. Keep the previous code and configuration with the backup. The SQLite backup API can produce a consistent snapshot.

```bash
umask 077
python3 - <<'PY'
import sqlite3
from datetime import datetime, timezone

filename = f"provia-{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}.sqlite3"
with sqlite3.connect("file:provia.sqlite3?mode=ro", uri=True) as source, sqlite3.connect(filename) as backup:
    source.backup(backup)
    assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
PY
```

For an existing Compose PostgreSQL database, use `pg_dump` before restarting the application.

```bash
umask 077
docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "provia-$(date +%Y%m%d-%H%M%S).dump"
```

Restore into a separate database to test the backup. To roll back a failed upgrade, stop writers and restore the backup with its corresponding code version. Keep any database writes made after the backup for reconciliation.

## Docker Compose

Copy `.env.example` to `.env` on a fresh deployment. For production set `DEBUG=0`, a unique `SECRET_KEY`, a strong `PGPASSWORD`, the HTTPS `APP_URL`, and the host and CSRF origin. Set credentials for the selected generation provider. Configure Telegram only where needed.

```bash
docker compose config --quiet
docker compose up --build -d
docker compose exec web python manage.py check --deploy
docker compose exec web python manage.py createsuperuser
```

Add `--profile telegram` to the Compose invocation if Telegram is configured. Run a single bot poller. The Compose gateway listens on `127.0.0.1:8080`. Configure the host's HTTPS ingress to preserve the original Host and overwrite `X-Forwarded-Proto` with the actual scheme. The database and Gunicorn have no published ports. Configure scheduled backups, monitoring, and a shared login-rate-limit cache before a public rollout.

For local HTTP preview configure `DEBUG=1` and `APP_URL=http://127.0.0.1:8080`. Use the native Ubuntu commands in [README.md](README.md) if Docker is unavailable.

## Preview rendering dependency

The Docker image installs DejaVu fonts. On Ubuntu, install `fonts-dejavu-core` before serving the new preview endpoints alongside the Python dependencies in `requirements.txt`. The image endpoint uses Django's configured cache and allows only fixed image widths and page indices.
