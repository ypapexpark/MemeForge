from __future__ import annotations

"""
Personal-free face swap worker.

Uses OpenCV Haar face detection + seamlessClone blending per frame.
This is intentionally dependency-light for day-1 usability.
Quality is "funny meme" grade, not Hollywood VFX.

Upgrade path (later): InsightFace / FaceFusion / GPU models behind same job API.
"""

from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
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


def _detect_largest_face(
    gray: np.ndarray, cascade: cv2.CascadeClassifier
) -> Optional[Tuple[int, int, int, int]]:
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48))
    if len(faces) == 0:
        return None
    # largest area
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    return int(x), int(y), int(w), int(h)


def _prepare_face_rgba(face_bgr: np.ndarray, size: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray]:
    """Resize source face and build elliptical mask."""
    w, h = size
    resized = cv2.resize(face_bgr, (w, h), interpolation=cv2.INTER_AREA)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.ellipse(mask, (w // 2, h // 2), (int(w * 0.45), int(h * 0.55)), 0, 0, 360, 255, -1)
    mask = cv2.GaussianBlur(mask, (21, 21), 0)
    return resized, mask


def _match_color_to_roi(src_bgr: np.ndarray, roi_bgr: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """
    Shift source face LAB mean/std toward the destination ROI (inside mask).
    Reduces plastic/green-screen look for meme-grade swaps.
    """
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
        # Blend std transfer so identity colors don't collapse completely
        scale = 0.65 * (t_std / s_std) + 0.35
        ch = (src_lab[:, :, c] - s_mean) * scale + t_mean
        out[:, :, c] = ch
    out = np.clip(out, 0, 255).astype(np.uint8)
    return cv2.cvtColor(out, cv2.COLOR_LAB2BGR)


def _blend_face(
    frame: np.ndarray,
    face_img: np.ndarray,
    box: Tuple[int, int, int, int],
    feather: float = 1.15,
) -> np.ndarray:
    x, y, w, h = box
    # Expand box slightly for better coverage
    cx, cy = x + w // 2, y + h // 2
    nw, nh = int(w * feather), int(h * feather)
    x1 = max(0, cx - nw // 2)
    y1 = max(0, cy - nh // 2)
    x2 = min(frame.shape[1], x1 + nw)
    y2 = min(frame.shape[0], y1 + nh)
    nw, nh = x2 - x1, y2 - y1
    if nw < 8 or nh < 8:
        return frame

    face_resized, mask = _prepare_face_rgba(face_img, (nw, nh))
    roi = frame[y1:y2, x1:x2]
    face_matched = _match_color_to_roi(face_resized, roi, mask)
    center = (x1 + nw // 2, y1 + nh // 2)

    try:
        # seamlessClone needs 3-channel mask-ish; use uint8 mask
        mixed = cv2.seamlessClone(face_matched, frame, mask, center, cv2.NORMAL_CLONE)
        return mixed
    except cv2.error:
        # Fallback alpha blend
        alpha = (mask.astype(np.float32) / 255.0)[..., None]
        roi_f = roi.astype(np.float32)
        fg = face_matched.astype(np.float32)
        out = (alpha * fg + (1 - alpha) * roi_f).astype(np.uint8)
        frame = frame.copy()
        frame[y1:y2, x1:x2] = out
        return frame


def _crop_face_from_image(path: Path, cascade: cv2.CascadeClassifier) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read face image.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    box = _detect_largest_face(gray, cascade)
    if box is None:
        # Use center square crop as fallback
        h, w = img.shape[:2]
        side = min(h, w)
        x = (w - side) // 2
        y = (h - side) // 2
        return img[y : y + side, x : x + side]
    x, y, w, h = box
    pad = int(0.25 * max(w, h))
    x1 = max(0, x - pad)
    y1 = max(0, y - pad)
    x2 = min(img.shape[1], x + w + pad)
    y2 = min(img.shape[0], y + h + pad)
    return img[y1:y2, x1:x2]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    progress(0.03, "Loading models…")
    video_name = request.get("video_file")
    face_name = request.get("face_file")
    if not video_name or not face_name:
        raise ValueError("video_file and face_file are required for face_swap")

    video_path = resolve_under(settings.uploads_path, video_name)
    face_path = resolve_under(settings.uploads_path, face_name)

    info = probe_video(video_path)
    cascade = _load_cascade()
    face_crop = _crop_face_from_image(face_path, cascade)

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

    # Simple temporal smoothing: reuse last box if detection fails briefly
    last_box: Optional[Tuple[int, int, int, int]] = None
    miss = 0
    faces_hit = 0
    idx = 0

    try:
        while idx < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            box = _detect_largest_face(gray, cascade)
            if box is not None:
                last_box = box
                miss = 0
                faces_hit += 1
            else:
                miss += 1
                if miss > 12:
                    last_box = None

            if last_box is not None:
                frame = _blend_face(frame, face_crop, last_box)

            writer.write(frame)
            idx += 1
            if total > 0 and idx % 10 == 0:
                progress(0.1 + 0.7 * min(1.0, idx / min(total, max_frames)), f"Swapping frames… {idx}")
            elif idx % 15 == 0:
                progress(0.1 + 0.7 * min(1.0, idx / max_frames), f"Swapping frames… {idx}")
    finally:
        cap.release()
        writer.release()

    if idx == 0:
        tmp_raw.unlink(missing_ok=True)
        raise RuntimeError("No frames read from video.")

    progress(0.85, "Muxing audio / re-encoding…")
    ffmpeg = require_ffmpeg()
    args = [
        ffmpeg,
        "-y",
        "-i",
        str(tmp_raw),
    ]
    if has_audio(video_path):
        args += ["-i", str(video_path), "-map", "0:v:0", "-map", "1:a:0?", "-shortest"]
    else:
        args += ["-map", "0:v:0"]
    args += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    try:
        run_cmd(args, timeout=900)
    finally:
        tmp_raw.unlink(missing_ok=True)

    progress(0.98, "Done")
    hit_rate = faces_hit / max(idx, 1)
    return {
        "output_file": out_name,
        "output_url": f"/api/files/outputs/{out_name}",
        "frames": idx,
        "face_hit_rate": round(hit_rate, 3),
        "engine": "opencv_haar_seamless_clone_color_match",
        "quality_note": "Meme-grade CPU swap + LAB color match. Upgrade to InsightFace later for sharper identity transfer.",
        "duration_probed": info.get("duration"),
    }
