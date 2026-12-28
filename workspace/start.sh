#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export BOOKING_DB="${BOOKING_DB:-$ROOT/backend/booking.sqlite3}"
(cd "$ROOT/backend" && python -m uvicorn app:app --host 127.0.0.1 --port 8000) &
BACKEND_PID=$!
trap 'kill $BACKEND_PID 2>/dev/null || true' EXIT
cd "$ROOT/frontend"
npm run dev
