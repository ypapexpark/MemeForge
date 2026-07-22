"""
Face identity transfer entrypoint.

Studio default: InsightFace inswapper (photoreal-oriented).
Fallback: OpenCV draft engine if models/deps unavailable.
"""

from __future__ import annotations

from typing import Any, Callable, Dict

from app.config import Settings
from app.workers.face_engines import run_face_swap

ProgressCb = Callable[[float, str], None]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    return run_face_swap(request, settings, progress)
