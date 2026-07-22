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
from app.export_presets import ffmpeg_encode_args, get_preset, normalize_platform, vf_fit_cover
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


def _face_area(face) -> float:
    return float((face.bbox[2] - face.bbox[0]) * (face.bbox[3] - face.bbox[1]))


def _largest_face(faces):
    if not faces:
        return None
    return max(faces, key=_face_area)


def _face_center_x(face) -> float:
    return float((face.bbox[0] + face.bbox[2]) * 0.5)


def _sort_faces_left_to_right(faces):
    return sorted(faces, key=_face_center_x)


def _select_targets(faces, mode: str, max_faces: int = 6):
    """
    face_target_mode:
      - largest: only the biggest face in the frame (default)
      - all: every detected face, same identity photo (up to max_faces)
      - slots: faces sorted left→right, each maps to a different identity photo
    """
    if not faces:
        return []
    mode = (mode or "largest").lower()
    if mode == "slots":
        return _sort_faces_left_to_right(faces)[: max(1, max_faces)]
    ordered = sorted(faces, key=_face_area, reverse=True)
    if mode == "all":
        return ordered[: max(1, max_faces)]
    return [ordered[0]]


def _normalize_target_mode(raw: Optional[str], num_identities: int = 1) -> str:
    m = (raw or "").strip().lower()
    if m in {"slots", "by_position", "ltr", "multi_slot", "multi_identity"}:
        return "slots"
    if m in {"all", "everyone", "all_faces", "multi"}:
        return "all"
    if m in {"largest", "star", "main"}:
        return "largest"
    # Auto: 2+ identity photos → left-to-right slots
    if num_identities >= 2:
        return "slots"
    return "largest"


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


def _collect_face_names(request: Dict[str, Any]) -> List[str]:
    """Prefer face_files list; fall back to face_file / face_file_2…"""
    names: List[str] = []
    raw_list = request.get("face_files")
    if isinstance(raw_list, list):
        for item in raw_list:
            if item and isinstance(item, str):
                names.append(item)
    if not names:
        single = request.get("face_file")
        if single:
            names.append(str(single))
        for i in range(2, 9):
            key = f"face_file_{i}"
            if request.get(key):
                names.append(str(request[key]))
    # de-dupe preserving order
    seen = set()
    out: List[str] = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out[:8]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    progress(0.02, "Studio engine · loading face models…")
    video_name = request.get("video_file")
    face_names = _collect_face_names(request)
    max_faces = int(request.get("max_faces") or max(6, len(face_names) or 1))
    max_faces = max(1, min(max_faces, 8))
    target_mode = _normalize_target_mode(request.get("face_target_mode"), num_identities=len(face_names))
    if not video_name or not face_names:
        raise ValueError("video_file and at least one face photo are required for face_swap")

    video_path = resolve_under(settings.uploads_path, video_name)
    info = probe_video(video_path)

    analyzer = _get_analyzer(settings)
    progress(0.08, f"Loading {len(face_names)} identity photo(s)…")
    source_faces = []
    for i, fname in enumerate(face_names):
        fpath = resolve_under(settings.uploads_path, fname)
        try:
            sf, _ = _load_source_face(analyzer, fpath)
        except ValueError as e:
            raise ValueError(f"인물 {i + 1} 사진: {e}") from e
        source_faces.append(sf)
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

    # Social platform export (instagram / tiktok / youtube_shorts / youtube)
    platform = normalize_platform(
        request.get("quality") or settings.face_swap_quality or "instagram"
    )
    export = get_preset(platform)
    label_res = export["res_label"]
    frame_stride = 1

    # Work at source size, cap long edge for CPU (export step scales to platform)
    max_long_edge = 1920
    long_edge = max(src_w, src_h)
    scale = 1.0 if long_edge <= max_long_edge else max_long_edge / float(long_edge)
    width = max(2, int(round(src_w * scale) // 2 * 2))
    height = max(2, int(round(src_h * scale) // 2 * 2))

    tmp_raw = settings.outputs_path / f"{uuid4().hex}_studio_raw.mp4"
    out_name = f"{uuid4().hex}_{platform}.mp4"
    out_path = settings.outputs_path / out_name
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out_fps = fps / frame_stride if frame_stride > 1 else fps
    writer = cv2.VideoWriter(str(tmp_raw), fourcc, out_fps, (width, height))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Failed to open video writer.")

    miss = 0
    faces_hit = 0  # frames where at least one face was swapped
    swaps_total = 0  # total face swap operations
    max_faces_in_frame = 0
    idx = 0
    written = 0
    tracker = None
    if target_mode == "slots" and len(source_faces) >= 1:
        from app.workers.face_track import FaceTracker

        tracker = FaceTracker(n_identities=len(source_faces))

    try:
        while idx < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_stride > 1 and (idx % frame_stride) != 0:
                idx += 1
                continue

            faces = analyzer.get(frame) or []
            if target_mode == "slots" and tracker is not None:
                bboxes = [tuple(map(float, f.bbox)) for f in faces]
                # limit new detections by area for noise
                if len(bboxes) > max_faces:
                    faces_sorted = sorted(faces, key=_face_area, reverse=True)[:max_faces]
                    bboxes = [tuple(map(float, f.bbox)) for f in faces_sorted]
                    face_by_box = {tuple(map(float, f.bbox)): f for f in faces_sorted}
                else:
                    face_by_box = {tuple(map(float, f.bbox)): f for f in faces}

                assignments = tracker.update(bboxes)
                max_faces_in_frame = max(max_faces_in_frame, len(assignments))
                if assignments:
                    miss = 0
                    faces_hit += 1
                else:
                    miss += 1
                for bbox, ident in assignments:
                    if ident < 0 or ident >= len(source_faces):
                        continue
                    # find best matching face object for swapper (needs landmark face)
                    target = face_by_box.get(tuple(bbox))
                    if target is None and faces:
                        # nearest center
                        tcx = (bbox[0] + bbox[2]) * 0.5
                        target = min(faces, key=lambda f: abs(_face_center_x(f) - tcx))
                    if target is None:
                        continue
                    try:
                        frame = swapper.get(frame, target, source_faces[ident], paste_back=True)
                        swaps_total += 1
                    except Exception:
                        pass
            else:
                targets = _select_targets(faces, target_mode, max_faces=max_faces)
                if targets:
                    miss = 0
                    faces_hit += 1
                    max_faces_in_frame = max(max_faces_in_frame, len(targets))
                    for ti, target in enumerate(targets):
                        src = source_faces[0]
                        try:
                            frame = swapper.get(frame, target, src, paste_back=True)
                            swaps_total += 1
                        except Exception:
                            pass
                else:
                    miss += 1

            if scale != 1.0:
                frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)

            writer.write(frame)
            written += 1
            idx += 1
            if written % 8 == 0:
                denom = min(total, max_frames) if total > 0 else max_frames
                mode_ko = {
                    "all": "전원·동일얼굴",
                    "slots": f"좌→우 {len(source_faces)}인",
                    "largest": "주인공만",
                }.get(target_mode, target_mode)
                progress(
                    0.15 + 0.7 * min(1.0, idx / max(denom, 1)),
                    f"얼굴 입히기({mode_ko})… {idx} · {export['title']}",
                )
    finally:
        cap.release()
        writer.release()

    if written == 0:
        tmp_raw.unlink(missing_ok=True)
        raise RuntimeError("No frames written from video.")

    tw, th, tfps = int(export["width"]), int(export["height"]), int(export["fps"])
    progress(0.88, f"{export['title']} 규격으로 저장… {label_res}")
    ffmpeg = require_ffmpeg()
    audio_ok = has_audio(video_path)
    args = [ffmpeg, "-y", "-i", str(tmp_raw)]
    if audio_ok:
        args += ["-i", str(video_path)]
    args += [
        "-vf",
        vf_fit_cover(tw, th, tfps),
        "-map",
        "0:v:0",
    ]
    if audio_ok:
        args += ["-map", "1:a:0?", "-shortest"]
    args += ffmpeg_encode_args(export, str(out_path), has_audio=audio_ok)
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
        "output_resolution": f"{tw}x{th}",
        "output_label": f"{export['title']} · {label_res}",
        "platform": platform,
        "face_hit_rate": round(faces_hit / max(written, 1), 3),
        "face_target_mode": target_mode,
        "identity_count": len(source_faces),
        "face_files": face_names,
        "swaps_total": swaps_total,
        "max_faces_in_one_frame": max_faces_in_frame,
        "engine": "insightface_inswapper",
        "quality_tier": platform,
        "quality": platform,
        "encode": {
            "codec": "h264",
            "crf": int(export["crf"]),
            "preset": export["x264_preset"],
            "audio": export["audio_br"],
            "fps": tfps,
            "aspect": export["aspect_label"],
        },
        "providers": _providers(),
        "quality_note": (
            f"{export['title']} 업로드용 {label_res}. "
            "정면·밝은 얼굴 사진일수록 결과가 좋습니다."
        ),
        "duration_probed": info.get("duration"),
    }
