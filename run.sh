#!/usr/bin/env bash
# Build the frontend (if needed) and serve the whole app on http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")"
[ -d frontend/dist ] || (cd frontend && npm install && npm run build)
cd backend
exec ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
