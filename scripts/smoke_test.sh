#!/usr/bin/env bash
# End-to-end smoke against a running MemeForge server (default :8790).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

TOKEN="${APP_ACCESS_TOKEN:?Set APP_ACCESS_TOKEN in .env}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8790}"
BASE="${1:-http://${HOST}:${PORT}}"

echo "== health =="
curl -sf -H "X-Access-Token: $TOKEN" "$BASE/api/health" | python3 -m json.tool

echo "== fixtures =="
python3 scripts/make_fixtures.py
FIX=data/fixtures

echo "== upload video =="
UP_V=$(curl -sf -H "X-Access-Token: $TOKEN" -F "file=@${FIX}/sample_video.mp4" "$BASE/api/upload")
VIDEO=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["file"])' "$UP_V")
echo "video=$VIDEO"

echo "== upload sticker =="
UP_I=$(curl -sf -H "X-Access-Token: $TOKEN" -F "file=@${FIX}/sample_sticker.png" "$BASE/api/upload")
IMAGE=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["file"])' "$UP_I")
echo "image=$IMAGE"

echo "== compose job =="
JOB=$(curl -sf -H "X-Access-Token: $TOKEN" -H "Content-Type: application/json" \
  -d "{\"job_type\":\"compose\",\"video_file\":\"$VIDEO\",\"image_file\":\"$IMAGE\",\"subtitle\":\"MemeForge OK\",\"position\":\"top_right\",\"overlay_scale\":0.25}" \
  "$BASE/api/jobs")
JID=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["id"])' "$JOB")
echo "job=$JID"

for _ in $(seq 1 60); do
  R=$(curl -sf -H "X-Access-Token: $TOKEN" "$BASE/api/jobs/$JID")
  ST=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["status"])' "$R")
  MSG=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("message",""))' "$R")
  echo "status=$ST · $MSG"
  if [[ "$ST" == "succeeded" || "$ST" == "failed" || "$ST" == "cancelled" ]]; then
    echo "$R" | python3 -m json.tool
    [[ "$ST" == "succeeded" ]]
    exit $?
  fi
  sleep 1
done

echo "timeout waiting for job" >&2
exit 1
