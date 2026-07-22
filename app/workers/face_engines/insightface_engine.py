"""
Studio face identity transfer via InsightFace (detection + inswapper).

Quality tier: studio (photorealistic-oriented).
CPU ONNX by default; GPU if onnxruntime-gpu / CUDA providers available.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

import cv2
import numpy as np

from app.config import Settings
from app.security import resolve_under
from app.workers.face_engines.model_bootstrap import ensure_inswapper, insightface_root
from app.workers.ffmpeg_util import has_audio, probe_video, require_ffmpeg, run_cmd

ProgressCb = Callable[[float, str], None]

_ANALYZER = None
_SWAPPER = None
_ANALYZER_ROOT: Optional[str] = None


def _providers() -> List[str]:
    import onnxruntime as ort

    available = ort.get_available_providers()
    ordered = []
    for p in ("CUDAExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"):
        if p in available:
            ordered.append(p)
    return ordered or ["CPUExecutionProvider"]


def _get_analyzer(settings: Settings):
    global _ANALYZER, _ANALYZER_ROOT
    root = str(insightface_root(settings))
    if _ANALYZER is not None and _ANALYZER_ROOT == root:
        return _ANALYZER
    from insightface.app import FaceAnalysis

    app = FaceAnalysis(
        name="buffalo_l",
        root=root,
        providers=_providers(),
    )
    # ctx_id=-1 → CPU; 0 → first GPU when available
    ctx = 0 if "CUDAExecutionProvider" in _providers() else -1
    app.prepare(ctx_id=ctx, det_size=(640, 640))
    _ANALYZER = app
    _ANALYZER_ROOT = root
    return app


def _get_swapper(settings: Settings, progress: ProgressCb):
    global _SWAPPER
    if _SWAPPER is not None:
        return _SWAPPER
    import insightface

    model_path = ensure_inswapper(settings, progress)
    swapper = insightface.model_zoo.get_model(
        str(model_path),
        providers=_providers(),
    )
    _SWAPPER = swapper
    return swapper


def _largest_face(faces):
    if not faces:
        return None
    return max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))


def _load_source_face(analyzer, face_path: Path):
    img = cv2.imread(str(face_path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read face image.")
    faces = analyzer.get(img)
    face = _largest_face(faces)
    if face is None:
        raise ValueError(
            "No face detected in the identity photo. Use a clear, front-facing, well-lit face."
        )
    return face, img


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    progress(0.02, "Studio engine · loading face models…")
    video_name = request.get("video_file")
    face_name = request.get("face_file")
    if not video_name or not face_name:
        raise ValueError("video_file and face_file are required for face_swap")

    video_path = resolve_under(settings.uploads_path, video_name)
    face_path = resolve_under(settings.uploads_path, face_name)
    info = probe_video(video_path)

    analyzer = _get_analyzer(settings)
    progress(0.08, "Loading identity from photo…")
    source_face, _ = _load_source_face(analyzer, face_path)
    swapper = _get_swapper(settings, progress)

    progress(0.12, "Opening video…")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("Failed to open video.")

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or info.get("width") or 720)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or info.get("height") or 1280)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    max_frames = int(fps * settings.max_video_seconds) if fps > 0 else settings.max_video_seconds * 24

    # Quality tiers (user-facing: 1080p / 720p / draft)
    quality = (request.get("quality") or settings.face_swap_quality or "studio").lower()
    if quality == "draft":
        max_long_edge = 1280  # ~720p class
        frame_stride = 2
        crf = "23"
        audio_br = "128k"
        preset = "veryfast"
        label_res = "720p급 (긴 변≤1280)"
    elif quality == "balanced":
        max_long_edge = 1920  # ~1080p class
        frame_stride = 1
        crf = "18"
        audio_br = "160k"
        preset = "medium"
        label_res = "1080p급 (긴 변≤1920)"
    else:
        quality = "studio"
        max_long_edge = 1920  # Full HD cap; never upscale above source
        frame_stride = 1
        crf = "16"
        audio_br = "192k"
        preset = "medium"
        label_res = "1080p 고화질 (긴 변≤1920, 원본 초과 확대 없음)"

    long_edge = max(src_w, src_h)
    scale = 1.0 if long_edge <= max_long_edge else max_long_edge / float(long_edge)
    width = max(2, int(round(src_w * scale) // 2 * 2))
    height = max(2, int(round(src_h * scale) // 2 * 2))

    tmp_raw = settings.outputs_path / f"{uuid4().hex}_studio_raw.mp4"
    out_name = f"{uuid4().hex}_identity.mp4"
    out_path = settings.outputs_path / out_name
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out_fps = fps / frame_stride if frame_stride > 1 else fps
    writer = cv2.VideoWriter(str(tmp_raw), fourcc, out_fps, (width, height))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Failed to open video writer.")

    last_face = None
    miss = 0
    faces_hit = 0
    idx = 0
    written = 0

    try:
        while idx < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_stride > 1 and (idx % frame_stride) != 0:
                idx += 1
                continue

            faces = analyzer.get(frame)
            target = _largest_face(faces)
            if target is not None:
                last_face = target
                miss = 0
                faces_hit += 1
                try:
                    # Always swap with the face detected on *this* frame for alignment.
                    frame = swapper.get(frame, target, source_face, paste_back=True)
                except Exception:
                    # keep original frame on rare swap failures
                    pass
            else:
                miss += 1
                if miss > 15:
                    last_face = None
                # Do not re-paste with a stale face object (causes warping / ghosting).

            if scale != 1.0:
                frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)

            writer.write(frame)
            written += 1
            idx += 1
            if written % 8 == 0:
                denom = min(total, max_frames) if total > 0 else max_frames
                progress(
                    0.15 + 0.7 * min(1.0, idx / max(denom, 1)),
                    f"고화질 얼굴 입히기… {idx} · {label_res}",
                )
    finally:
        cap.release()
        writer.release()

    if written == 0:
        tmp_raw.unlink(missing_ok=True)
        raise RuntimeError("No frames written from video.")

    progress(0.88, f"H.264 저장 중… {label_res} · CRF {crf}")
    ffmpeg = require_ffmpeg()
    args = [ffmpeg, "-y", "-i", str(tmp_raw)]
    if has_audio(video_path):
        args += ["-i", str(video_path), "-map", "0:v:0", "-map", "1:a:0?", "-shortest"]
    else:
        args += ["-map", "0:v:0"]
    args += [
        "-c:v", "libx264", "-preset", preset, "-crf", crf,
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", audio_br,
        "-movflags", "+faststart", str(out_path),
    ]
    try:
        run_cmd(args, timeout=1200)
    finally:
        tmp_raw.unlink(missing_ok=True)

    progress(0.98, "Done")
    return {
        "output_file": out_name,
        "output_url": f"/api/files/outputs/{out_name}",
        "frames": written,
        "source_frames_scanned": idx,
        "source_resolution": f"{src_w}x{src_h}",
        "output_resolution": f"{width}x{height}",
        "output_label": label_res,
        "face_hit_rate": round(faces_hit / max(written, 1), 3),
        "engine": "insightface_inswapper",
        "quality_tier": quality,
        "quality": quality,
        "encode": {"codec": "h264", "crf": int(crf), "preset": preset, "audio": audio_br},
        "providers": _providers(),
        "quality_note": (
            f"{label_res}. InsightFace identity transfer. "
            "정면·밝은 얼굴 사진과 1080p 원본 영상이 가장 좋습니다."
        ),
        "duration_probed": info.get("duration"),
    }
