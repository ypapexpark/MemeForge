#!/usr/bin/env python3
"""CLI wrapper around app.local_fixtures."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.local_fixtures import ensure_fixtures  # noqa: E402


def main() -> int:
    paths = ensure_fixtures()
    for k, p in paths.items():
        print(f"Wrote {k}: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
