#!/bin/sh
# Restores a pg_dump (custom format) produced by backup.sh into the
# production Postgres. Defaults to the most recent dump in backups/ if no
# path is given. See docs/runbook.md for the full disaster-recovery steps.
set -euo pipefail

cd "$(dirname "$0")/../.."

if [ ! -f .env.production ]; then
    echo "Missing .env.production (copy .env.production.example and fill it in)." >&2
    exit 1
fi
set -a
. ./.env.production
set +a

DUMP_PATH="${1:-}"
if [ -z "$DUMP_PATH" ]; then
    DUMP_PATH=$(ls -t backups/*.dump 2>/dev/null | head -1)
fi
if [ -z "$DUMP_PATH" ] || [ ! -f "$DUMP_PATH" ]; then
    echo "No dump file found. Pass one explicitly: ./backend/scripts/restore.sh backups/churn_<timestamp>.dump" >&2
    exit 1
fi

echo "Restoring $DUMP_PATH ..."
cat "$DUMP_PATH" | docker compose -f docker-compose.prod.yml exec -T postgres \
    pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-privileges

# The dump already includes alembic_version, so the schema comes back
# whole - no need to re-run migrations. Restart the app so its connection
# pool doesn't hold any stale state from the destructive restore.
docker compose -f docker-compose.prod.yml restart backend

echo "Restore complete. Log in and confirm your data is back."
