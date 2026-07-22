"""
Sample frames from a video and estimate concurrent face counts.

Used for UX guidance: "이 영상은 최대 N명이 같이 나옵니다 → 사진 N장 올려 주세요".
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2

from app.config import Settings
from app.security import resolve_under

ProgressCb = Callable[[float, str], None]


def _sample_indices(total: int, max_samples: int) -> List[int]:
    if total <= 0:
        return [0]
    n = max(1, min(max_samples, total))
    if n == 1:
        return [0]
    return [int(round(i * (total - 1) / (n - 1))) for i in range(n)]


def _count_faces_insightface(frame, analyzer) -> int:
    faces = analyzer.get(frame)
    return len(faces or [])


def _count_faces_opencv(frame, cascade) -> int:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
    return len(faces)


def analyze_video(
    request: Dict[str, Any],
    settings: Settings,
    progress: Optional[ProgressCb] = None,
) -> Dict[str, Any]:
    def prog(p: float, m: str) -> None:
        if progress:
            progress(p, m)

    video_name = request.get("video_file")
    if not video_name:
        raise ValueError("video_file is required")
    video_path = resolve_under(settings.uploads_path, str(video_name))

    max_samples = int(request.get("max_samples") or 24)
    max_samples = max(8, min(max_samples, 48))

    prog(0.05, "영상 여는 중…")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("영상을 열 수 없습니다.")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration = (total / fps) if fps > 0 and total > 0 else 0.0

    # Prefer InsightFace when available
    engine = "opencv"
    analyzer = None
    cascade = None
    try:
        from app.workers.face_engines.insightface_engine import _get_analyzer

        analyzer = _get_analyzer(settings)
        engine = "insightface"
    except Exception:
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        cascade = cv2.CascadeClassifier(str(path))
        if cascade.empty():
            cap.release()
            raise RuntimeError("얼굴 감지 엔진을 불러오지 못했습니다.")

    indices = _sample_indices(total if total > 0 else max_samples * 10, max_samples)
    per_frame: List[Dict[str, Any]] = []
    counts: List[int] = []

    prog(0.1, "샘플 프레임에서 얼굴 수 세는 중…")
    for si, fi in enumerate(indices):
        if total > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        if engine == "insightface":
            c = _count_faces_insightface(frame, analyzer)
        else:
            c = _count_faces_opencv(frame, cascade)
        counts.append(c)
        tsec = (fi / fps) if fps > 0 else 0.0
        per_frame.append({"frame_index": fi, "time_sec": round(tsec, 2), "face_count": c})
        if (si + 1) % 4 == 0:
            prog(0.1 + 0.8 * (si + 1) / max(len(indices), 1), f"분석 중… {si + 1}/{len(indices)}")

    cap.release()

    if not counts:
        raise RuntimeError("프레임을 읽지 못했습니다.")

    max_concurrent = max(counts)
    # robust-ish peak: 90th percentile of counts
    sc = sorted(counts)
    p90 = sc[min(len(sc) - 1, int(len(sc) * 0.9))]
    suggested = int(max(1, min(4, max(max_concurrent, p90))))

    # Moments where peak concurrency appears
    peak_times = (
        [x["time_sec"] for x in per_frame if x["face_count"] == max_concurrent][:5]
        if max_concurrent > 0
        else []
    )

    guide = (
        f"이 영상은 샘플 기준으로 한 화면에 최대 <strong>{max_concurrent}명</strong>이 잡혔습니다. "
        f"→ 인원 <strong>{suggested}명</strong>을 고르고 얼굴 사진 <strong>{suggested}장</strong>을 "
        f"왼쪽→오른쪽 순으로 올려 주세요."
        if max_concurrent >= 1
        else "얼굴을 거의 찾지 못했습니다. 밝은 정면 영상이거나 인원 수를 직접 골라 주세요."
    )

    prog(1.0, "분석 완료")
    return {
        "ok": True,
        "video_file": video_name,
        "engine": engine,
        "duration_sec": round(duration, 2),
        "fps": round(fps, 2),
        "resolution": f"{width}x{height}",
        "frames_total": total,
        "samples": len(counts),
        "max_concurrent_faces": max_concurrent,
        "p90_concurrent_faces": int(p90),
        "suggested_person_count": suggested,
        "suggested_photo_count": suggested,
        "peak_times_sec": peak_times,
        "histogram": {str(i): counts.count(i) for i in range(0, max(counts) + 1)},
        "samples_detail": per_frame[:40],
        "guide_html": guide,
        "assignment": "left_to_right_slots",
        "note": "샘플링 추정치입니다. 가려짐·옆모습에서는 인원이 덜 잡힐 수 있습니다.",
    }
