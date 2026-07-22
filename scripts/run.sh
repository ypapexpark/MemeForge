#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q -r requirements.txt

export PYTHONPATH=.
if [[ ! -f .env ]]; then
  cp .env.example .env
  # generate token if still placeholder
  if grep -q 'change-me-to-a-long-random-string' .env; then
    TOK=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
    if [[ "$(uname)" == "Darwin" ]]; then
      sed -i '' "s/change-me-to-a-long-random-string/${TOK}/" .env
    else
      sed -i "s/change-me-to-a-long-random-string/${TOK}/" .env
    fi
    echo "Generated APP_ACCESS_TOKEN in .env"
  fi
fi

# Load simple KEY=VAL from .env for host/port display (uvicorn reads via pydantic)
set -a
# shellcheck disable=SC1091
source .env
set +a

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8790}"

exec python -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload
