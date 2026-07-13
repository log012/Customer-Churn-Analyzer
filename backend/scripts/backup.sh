#!/bin/sh
# Takes a pg_dump of the production Postgres (custom format: compressed,
# supports selective pg_restore) into backups/ at the repo root.
#
# Nightly cron example (from the repo root):
#   0 2 * * * cd /path/to/repo && ./backend/scripts/backup.sh >> backups/backup.log 2>&1
#
# Off-site copy (Backblaze B2 / DigitalOcean Spaces, S3-compatible) is
# deliberately NOT wired up here - no credentials to fabricate. Once you
# have a real bucket, uncomment and adjust one of these after the dump is
# written below:
#   rclone copy "$DUMP_PATH" "$RCLONE_REMOTE:$B2_BUCKET/"
#   aws s3 cp "$DUMP_PATH" "s3://$B2_BUCKET/" --endpoint-url "$S3_ENDPOINT"
set -euo pipefail

cd "$(dirname "$0")/../.."

if [ ! -f .env.production ]; then
    echo "Missing .env.production (copy .env.production.example and fill it in)." >&2
    exit 1
fi
set -a
. ./.env.production
set +a

mkdir -p backups
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DUMP_PATH="backups/churn_${TIMESTAMP}.dump"

docker compose -f docker-compose.prod.yml exec -T postgres \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -F c > "$DUMP_PATH"

echo "Backup written to $DUMP_PATH"
ls -lh "$DUMP_PATH"
