#!/usr/bin/env bash
# Alias: prefer ./scripts/dev.sh for Mac testing.
set -euo pipefail
cd "$(dirname "$0")/.."
exec ./scripts/dev.sh "$@"
