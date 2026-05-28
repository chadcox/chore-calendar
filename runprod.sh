#!/bin/bash
# Production server for Family Chore Calendar.
# Intended for systemd: use Type=simple with this script as ExecStart.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

UVICORN="$ROOT/.venv/bin/uvicorn"
if [[ ! -x "$UVICORN" ]]; then
  echo "runprod.sh: missing $UVICORN" >&2
  echo "On the server, run:" >&2
  echo "  cd $ROOT" >&2
  echo "  python3 -m venv .venv" >&2
  echo "  .venv/bin/pip install -r requirements.txt" >&2
  exit 127
fi

if [[ -f "$ROOT/.env" ]]; then
  # shellcheck disable=SC1091
  set -a
  source "$ROOT/.env"
  set +a
fi

: "${CHORE_HOST:=0.0.0.0}"
: "${CHORE_PORT:=8080}"
# SQLite: use one worker to avoid concurrent write issues.
: "${CHORE_WORKERS:=1}"

exec "$UVICORN" main:app \
  --host "$CHORE_HOST" \
  --port "$CHORE_PORT" \
  --workers "$CHORE_WORKERS" \
  --no-access-log \
  --log-level "${CHORE_LOG_LEVEL:-info}"
