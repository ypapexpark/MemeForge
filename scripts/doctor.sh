#!/usr/bin/env bash
# Preflight for MacBook local web testing.
set -euo pipefail
cd "$(dirname "$0")/.."

ok=0
warn=0
fail=0

pass() { echo "  OK  · $*"; ok=$((ok + 1)); }
note() { echo " WARN · $*"; warn=$((warn + 1)); }
bad()  { echo " FAIL · $*"; fail=$((fail + 1)); }

echo "MemeForge doctor (web-local-first)"
echo "cwd: $(pwd)"
echo

if command -v python3 >/dev/null; then
  pass "python3 $(python3 --version 2>&1 | awk '{print $2}')"
else
  bad "python3 missing"
fi

if command -v ffmpeg >/dev/null; then
  pass "ffmpeg $(ffmpeg -version 2>&1 | head -1 | awk '{print $3}')"
else
  bad "ffmpeg missing — brew install ffmpeg"
fi

if command -v ffprobe >/dev/null; then
  pass "ffprobe present"
else
  bad "ffprobe missing"
fi

if [[ -d .venv ]]; then
  pass ".venv exists"
else
  note ".venv missing — ./scripts/dev.sh will create it"
fi

if [[ -f .env ]]; then
  pass ".env present"
  # shellcheck disable=SC1091
  set -a; source .env; set +a
  if [[ "${HOST:-127.0.0.1}" == "127.0.0.1" || "${HOST:-}" == "localhost" ]]; then
    pass "HOST is loopback (${HOST:-127.0.0.1}) — local bootstrap safe"
  else
    bad "HOST=${HOST} is not loopback — do not expose local bootstrap"
  fi
  if [[ -n "${APP_ACCESS_TOKEN:-}" && "${APP_ACCESS_TOKEN}" != "change-me-to-a-long-random-string" ]]; then
    pass "APP_ACCESS_TOKEN set"
  else
    note "APP_ACCESS_TOKEN placeholder — dev.sh will generate one"
  fi
else
  note ".env missing — will be created from .env.example"
fi

if [[ -f data/models/inswapper_128.onnx ]]; then
  SZ=$(wc -c < data/models/inswapper_128.onnx | tr -d ' ')
  pass "inswapper model present (${SZ} bytes)"
else
  note "inswapper model not downloaded yet (first identity render will fetch ~500MB)"
fi

PORT="${PORT:-8790}"
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  pass "port $PORT already listening (server may be running)"
else
  note "port $PORT free — start with ./scripts/dev.sh"
fi

echo
echo "summary: ok=$ok warn=$warn fail=$fail"
if [[ "$fail" -gt 0 ]]; then
  exit 1
fi
exit 0
