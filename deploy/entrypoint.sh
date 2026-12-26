#!/usr/bin/env bash
# Container entrypoint (D-033): run migrations if enabled, then start uvicorn.
set -euo pipefail

if [ "${RUN_MIGRATIONS_ON_STARTUP:-true}" = "true" ]; then
    echo "[entrypoint] Running alembic upgrade head..."
    alembic upgrade head
    echo "[entrypoint] Migrations applied."
else
    echo "[entrypoint] RUN_MIGRATIONS_ON_STARTUP=false, skipping migrations."
fi

exec uvicorn main:app --host 0.0.0.0 --port 8000