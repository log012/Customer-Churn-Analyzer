#!/bin/sh
set -e

# ${PORT:-8000}: falls back to 8000 (docker-compose, where this service is
# only ever reached privately at a fixed port) but respects Railway's own
# injected PORT if set - harmless either way since docker-compose never
# sets PORT for this service.
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
