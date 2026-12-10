#!/usr/bin/env bash
# Start the API (FastAPI, :8000) and the web app (Next.js, :3000) together; Ctrl-C stops both.
#   ./run.sh          production build of the web app (rebuilt when frontend sources change)
#   DEV=1 ./run.sh    hot-reloading dev servers for both
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
API_PORT=${API_PORT:-8000}
WEB_PORT=${PORT:-3000}

[ -d frontend/node_modules ] || (cd frontend && npm install)

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup EXIT INT TERM

cd "$ROOT/backend"
if [ -n "${DEV:-}" ]; then
  ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" --reload &
else
  ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" &
fi
pids+=($!)

cd "$ROOT/frontend"
export API_URL="http://127.0.0.1:$API_PORT"
if [ -n "${DEV:-}" ]; then
  ./node_modules/.bin/next dev -p "$WEB_PORT" &
else
  # Rewrite targets are fixed at build time, so rebuild when the sources or the API address change.
  if [ ! -f .next/BUILD_ID ] || [ "$(cat .next/API_URL 2>/dev/null)" != "$API_URL" ] \
     || [ -n "$(find src next.config.ts postcss.config.mjs package.json -newer .next/BUILD_ID -print -quit)" ]; then
    npm run build
    echo "$API_URL" > .next/API_URL
  fi
  ./node_modules/.bin/next start -p "$WEB_PORT" -H 127.0.0.1 &
fi
pids+=($!)

echo "Open http://127.0.0.1:$WEB_PORT  (API on :$API_PORT)"
wait -n
