"""
Draft / fallback face swap — OpenCV Haar + seamlessClone + LAB color match.

Quality tier: draft (not studio). Kept for offline zero-model boots.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import uuid4

import cv2
import numpy as np

from app.config import Settings
from app.security import resolve_under
from app.workers.ffmpeg_util import has_audio, probe_video, require_ffmpeg, run_cmd

ProgressCb = Callable[[float, str], None]


def _load_cascade() -> cv2.CascadeClassifier:
    path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    cascade = cv2.CascadeClassifier(str(path))
    if cascade.empty():
        raise RuntimeError("Failed to load OpenCV face cascade.")
    return cascade


def _detect_faces(
    gray: np.ndarray, cascade: cv2.CascadeClassifier
) -> List[Tuple[int, int, int, int]]:
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
    if len(faces) == 0:
        return []
    ordered = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
    return [(int(x), int(y), int(w), int(h)) for x, y, w, h in ordered]


def _detect_largest_face(
    gray: np.ndarray, cascade: cv2.CascadeClassifier
) -> Optional[Tuple[int, int, int, int]]:
    faces = _detect_faces(gray, cascade)
    return faces[0] if faces else None


def _prepare_face(face_bgr: np.ndarray, size: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray]:
    w, h = size
    resized = cv2.resize(face_bgr, (w, h), interpolation=cv2.INTER_AREA)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.ellipse(mask, (w // 2, h // 2), (int(w * 0.45), int(h * 0.55)), 0, 0, 360, 255, -1)
    mask = cv2.GaussianBlur(mask, (21, 21), 0)
    return resized, mask


def _match_color(src_bgr: np.ndarray, roi_bgr: np.ndarray, mask: np.ndarray) -> np.ndarray:
    if roi_bgr.shape[:2] != src_bgr.shape[:2]:
        return src_bgr
    m = mask > 32
    if int(m.sum()) < 64:
        return src_bgr
    src_lab = cv2.cvtColor(src_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    roi_lab = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    out = src_lab.copy()
    for c in range(3):
        s = src_lab[:, :, c][m]
        t = roi_lab[:, :, c][m]
        s_mean, s_std = float(s.mean()), float(s.std()) + 1e-5
        t_mean, t_std = float(t.mean()), float(t.std()) + 1e-5
        scale = 0.65 * (t_std / s_std) + 0.35
        out[:, :, c] = (src_lab[:, :, c] - s_mean) * scale + t_mean
    out = np.clip(out, 0, 255).astype(np.uint8)
    return cv2.cvtColor(out, cv2.COLOR_LAB2BGR)


def _blend_face(frame: np.ndarray, face_img: np.ndarray, box: Tuple[int, int, int, int]) -> np.ndarray:
    x, y, w, h = box
    cx, cy = x + w // 2, y + h // 2
    nw, nh = int(w * 1.15), int(h * 1.15)
    x1 = max(0, cx - nw // 2)
    y1 = max(0, cy - nh // 2)
    x2 = min(frame.shape[1], x1 + nw)
    y2 = min(frame.shape[0], y1 + nh)
    nw, nh = x2 - x1, y2 - y1
    if nw < 8 or nh < 8:
        return frame

    face_resized, mask = _prepare_face(face_img, (nw, nh))
    roi = frame[y1:y2, x1:x2]
    face_matched = _match_color(face_resized, roi, mask)
    center = (x1 + nw // 2, y1 + nh // 2)
    try:
        return cv2.seamlessClone(face_matched, frame, mask, center, cv2.NORMAL_CLONE)
    except cv2.error:
        alpha = (mask.astype(np.float32) / 255.0)[..., None]
        out = (alpha * face_matched.astype(np.float32) + (1 - alpha) * roi.astype(np.float32)).astype(
            np.uint8
        )
        frame = frame.copy()
        frame[y1:y2, x1:x2] = out
        return frame


def _crop_face(path: Path, cascade: cv2.CascadeClassifier) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read face image.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    box = _detect_largest_face(gray, cascade)
    if box is None:
        h, w = img.shape[:2]
        side = min(h, w)
        x = (w - side) // 2
        y = (h - side) // 2
        return img[y : y + side, x : x + side]
    x, y, w, h = box
    pad = int(0.25 * max(w, h))
    x1, y1 = max(0, x - pad), max(0, y - pad)
    x2, y2 = min(img.shape[1], x + w + pad), min(img.shape[0], y + h + pad)
    return img[y1:y2, x1:x2]


def _collect_face_names(request: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    raw_list = request.get("face_files")
    if isinstance(raw_list, list):
        for item in raw_list:
            if item and isinstance(item, str):
                names.append(item)
    if not names and request.get("face_file"):
        names.append(str(request["face_file"]))
        for i in range(2, 9):
            if request.get(f"face_file_{i}"):
                names.append(str(request[f"face_file_{i}"]))
    seen = set()
    out: List[str] = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out[:8]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    progress(0.03, "Draft engine · loading detectors…")
    video_name = request.get("video_file")
    face_names = _collect_face_names(request)
    n_id = len(face_names)
    target_mode = (request.get("face_target_mode") or "").strip().lower()
    if target_mode in {"slots", "by_position", "ltr", "multi_slot", "multi_identity"}:
        target_mode = "slots"
    elif target_mode in {"all", "everyone", "all_faces", "multi"}:
        target_mode = "all"
    elif target_mode in {"largest", "star", "main"}:
        target_mode = "largest"
    else:
        target_mode = "slots" if n_id >= 2 else "largest"
    max_faces = max(1, min(int(request.get("max_faces") or max(6, n_id or 1)), 8))
    if not video_name or not face_names:
        raise ValueError("video_file and at least one face photo are required for face_swap")

    video_path = resolve_under(settings.uploads_path, video_name)
    info = probe_video(video_path)
    cascade = _load_cascade()
    face_crops = []
    for i, fname in enumerate(face_names):
        fpath = resolve_under(settings.uploads_path, fname)
        face_crops.append(_crop_face(fpath, cascade))

    progress(0.08, "Opening video…")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("Failed to open video.")

    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or info.get("width") or 720)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or info.get("height") or 1280)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    max_frames = int(fps * settings.max_video_seconds) if fps > 0 else settings.max_video_seconds * 24

    tmp_raw = settings.outputs_path / f"{uuid4().hex}_faceswap_raw.mp4"
    out_name = f"{uuid4().hex}_faceswap.mp4"
    out_path = settings.outputs_path / out_name
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(tmp_raw), fourcc, fps, (width, height))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Failed to open video writer.")

    miss = 0
    faces_hit = 0
    swaps_total = 0
    idx = 0
    try:
        while idx < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            boxes = _detect_faces(gray, cascade)
            if target_mode == "slots":
                # left → right by center x
                boxes = sorted(boxes, key=lambda b: b[0] + b[2] / 2)[:max_faces]
            elif target_mode == "all":
                boxes = boxes[:max_faces]
            else:
                boxes = boxes[:1]
            if boxes:
                miss = 0
                faces_hit += 1
                for bi, box in enumerate(boxes):
                    if target_mode == "slots":
                        if bi >= len(face_crops):
                            break
                        crop = face_crops[bi]
                    else:
                        crop = face_crops[0]
                    frame = _blend_face(frame, crop, box)
                    swaps_total += 1
            else:
                miss += 1
            writer.write(frame)
            idx += 1
            if idx % 12 == 0:
                denom = min(total, max_frames) if total > 0 else max_frames
                progress(0.1 + 0.7 * min(1.0, idx / max(denom, 1)), f"Draft swap… {idx}")
    finally:
        cap.release()
        writer.release()

    if idx == 0:
        tmp_raw.unlink(missing_ok=True)
        raise RuntimeError("No frames read from video.")

    progress(0.85, "Muxing audio / encoding…")
    ffmpeg = require_ffmpeg()
    args = [ffmpeg, "-y", "-i", str(tmp_raw)]
    if has_audio(video_path):
        args += ["-i", str(video_path), "-map", "0:v:0", "-map", "1:a:0?", "-shortest"]
    else:
        args += ["-map", "0:v:0"]
    args += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(out_path),
    ]
    try:
        run_cmd(args, timeout=900)
    finally:
        tmp_raw.unlink(missing_ok=True)

    progress(0.98, "Done")
    return {
        "output_file": out_name,
        "output_url": f"/api/files/outputs/{out_name}",
        "frames": idx,
        "face_hit_rate": round(faces_hit / max(idx, 1), 3),
        "face_target_mode": target_mode,
        "identity_count": len(face_crops),
        "face_files": face_names,
        "swaps_total": swaps_total,
        "engine": "opencv_draft",
        "quality_tier": "draft",
        "quality_note": "Draft engine. For photoreal identity transfer use InsightFace studio engine.",
        "duration_probed": info.get("duration"),
    }
