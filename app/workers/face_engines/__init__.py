"""Face identity engines for studio-quality face swap."""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from app.config import Settings

ProgressCb = Callable[[float, str], None]


def list_engines() -> List[str]:
    out = ["opencv"]
    try:
        import insightface  # noqa: F401
        import onnxruntime  # noqa: F401

        out.insert(0, "insightface")
    except Exception:
        pass
    return out


def resolve_engine_name(settings: Settings) -> str:
    preferred = (settings.face_swap_engine or "auto").lower()
    available = list_engines()
    if preferred == "auto":
        return available[0]
    if preferred in available:
        return preferred
    # requested but missing → fall back with explicit note later
    return available[0]


def run_face_swap(
    request: Dict[str, Any],
    settings: Settings,
    progress: ProgressCb,
) -> Dict[str, Any]:
    name = resolve_engine_name(settings)
    if name == "insightface":
        from app.workers.face_engines.insightface_engine import run as run_if

        try:
            return run_if(request, settings, progress)
        except Exception as e:
            # Security/ops: never crash the whole worker if model missing —
            # fall back to OpenCV draft so studio stays usable offline.
            progress(0.05, f"InsightFace unavailable ({e}); falling back to draft engine…")
            from app.workers.face_engines.opencv_engine import run as run_cv

            result = run_cv(request, settings, progress)
            result["fallback_from"] = "insightface"
            result["fallback_error"] = str(e)[:400]
            return result

    from app.workers.face_engines.opencv_engine import run as run_cv

    return run_cv(request, settings, progress)
