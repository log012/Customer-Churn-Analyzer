# Pinned to the exact Python version requirements.txt's dependencies were
# resolved against (this repo's dev environment) - every C-extension
# dependency here (psycopg2-binary, argon2-cffi, uvicorn[standard]'s
# httptools/uvloop/websockets/watchfiles, pandas, matplotlib) already ships
# a manylinux wheel for this exact version, so nothing needs to compile
# from source at build time.
FROM python:3.14.4-slim-bookworm

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY alembic/ alembic/
COPY alembic.ini .
COPY scripts/ scripts/
COPY docker-entrypoint.sh .

# Runs as a real user, not root - only the app dir needs to be writable by
# it, and only because pip installed packages as root above; nothing at
# runtime writes to disk outside the container's default-writable /tmp
# (the Excel report endpoint uses tempfile.TemporaryDirectory() only).
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app && chmod +x docker-entrypoint.sh
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health', timeout=3)"

ENTRYPOINT ["./docker-entrypoint.sh"]
