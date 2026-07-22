#!/usr/bin/env bash
# One-command MacBook web studio launch.
# - venv + deps
# - .env token
# - doctor preflight
# - uvicorn on 127.0.0.1:8790
# - open browser (macOS)
set -euo pipefail
cd "$(dirname "$0")/.."

OPEN_BROWSER=1
NO_RELOAD=0
for arg in "$@"; do
  case "$arg" in
    --no-open) OPEN_BROWSER=0 ;;
    --no-reload) NO_RELOAD=1 ;;
    -h|--help)
      echo "Usage: ./scripts/dev.sh [--no-open] [--no-reload]"
      exit 0
      ;;
  esac
done

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# Install only when requirements change (faster restarts)
REQ_HASH_FILE=.venv/.requirements.sha256
REQ_HASH=$(shasum -a 256 requirements.txt | awk '{print $1}')
if [[ ! -f "$REQ_HASH_FILE" || "$(cat "$REQ_HASH_FILE")" != "$REQ_HASH" ]]; then
  echo "Installing Python deps…"
  pip install -q -r requirements.txt
  echo "$REQ_HASH" > "$REQ_HASH_FILE"
fi

export PYTHONPATH=.

if [[ ! -f .env ]]; then
  cp .env.example .env
fi

# Ensure real token
if grep -q 'change-me-to-a-long-random-string' .env || ! grep -q '^APP_ACCESS_TOKEN=.\+' .env; then
  TOK=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
  if grep -q '^APP_ACCESS_TOKEN=' .env; then
    if [[ "$(uname)" == "Darwin" ]]; then
      sed -i '' "s|^APP_ACCESS_TOKEN=.*|APP_ACCESS_TOKEN=${TOK}|" .env
    else
      sed -i "s|^APP_ACCESS_TOKEN=.*|APP_ACCESS_TOKEN=${TOK}|" .env
    fi
  else
    echo "APP_ACCESS_TOKEN=${TOK}" >> .env
  fi
  echo "Generated APP_ACCESS_TOKEN"
fi

# Force safe local defaults if missing
grep -q '^HOST=' .env || echo 'HOST=127.0.0.1' >> .env
grep -q '^PORT=' .env || echo 'PORT=8790' >> .env
grep -q '^ALLOW_LOCAL_BOOTSTRAP=' .env || echo 'ALLOW_LOCAL_BOOTSTRAP=true' >> .env
grep -q '^APP_MODE=' .env || echo 'APP_MODE=personal_free' >> .env

set -a
# shellcheck disable=SC1091
source .env
set +a

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8790}"

if [[ "$HOST" != "127.0.0.1" && "$HOST" != "localhost" && "$HOST" != "::1" ]]; then
  echo "ERROR: dev.sh requires loopback HOST (got $HOST). Edit .env" >&2
  exit 1
fi

./scripts/doctor.sh || true

URL="http://${HOST}:${PORT}"
echo
echo "============================================================"
echo " MemeForge web studio (Mac local-first)"
echo "  $URL"
echo "  Browser auto-unlock via /api/local/bootstrap (loopback only)"
echo "  Stop: Ctrl+C"
echo "============================================================"
echo

# Open browser slightly after server boots
if [[ "$OPEN_BROWSER" -eq 1 && "$(uname)" == "Darwin" ]]; then
  (sleep 1.6 && open "$URL") &
fi

RELOAD_ARGS=(--reload)
if [[ "$NO_RELOAD" -eq 1 ]]; then
  RELOAD_ARGS=()
fi

exec python -m uvicorn app.main:app --host "$HOST" --port "$PORT" "${RELOAD_ARGS[@]}"
