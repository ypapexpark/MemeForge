from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont


class FFmpegError(RuntimeError):
    pass


def require_ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise FFmpegError("ffmpeg not found on PATH. Install ffmpeg first.")
    return path


def require_ffprobe() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise FFmpegError("ffprobe not found on PATH.")
    return path


def run_cmd(args: List[str], timeout: int = 600) -> subprocess.CompletedProcess:
    """Run subprocess with argv list only (never shell=True)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise FFmpegError(f"Command timed out after {timeout}s: {args[0]}") from e
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise FFmpegError(err[-2000:] or f"Command failed: {args[0]}")
    return proc


def probe_video(path: Path) -> Dict[str, Any]:
    ffprobe = require_ffprobe()
    args = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = run_cmd(args, timeout=60)
    data = json.loads(proc.stdout or "{}")
    duration = float(data.get("format", {}).get("duration") or 0)
    width = height = 0
    for s in data.get("streams") or []:
        if s.get("codec_type") == "video":
            width = int(s.get("width") or 0)
            height = int(s.get("height") or 0)
            break
    return {"duration": duration, "width": width, "height": height, "raw": data}


def has_audio(path: Path) -> bool:
    info = probe_video(path)
    for s in (info.get("raw") or {}).get("streams") or []:
        if s.get("codec_type") == "audio":
            return True
    return False


def render_subtitle_png(text: str, video_w: int, out_path: Path) -> Path:
    """
    Render subtitle as transparent PNG.
    Avoids ffmpeg drawtext (often missing when libfreetype is not compiled in).
    """
    text = (text or "").strip()[:80]
    if not text:
        raise ValueError("empty subtitle")

    w = max(320, video_w or 720)
    h = 120
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/AppleGothic.ttf", 40)
    except Exception:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 40)
        except Exception:
            font = ImageFont.load_default()

    # measure
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = max(0, (w - tw) // 2)
    y = max(0, (h - th) // 2 - 4)

    # shadow / border
    for dx, dy in [(-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, 2)]:
        draw.text((x + dx, y + dy), text, font=font, fill=(0, 0, 0, 220))
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def compose_overlay(
    video: Path,
    output: Path,
    overlay_image: Optional[Path] = None,
    overlay_x: str = "W-w-40",
    overlay_y: str = "40",
    overlay_scale: float = 0.28,
    subtitle: str = "",
    max_seconds: int = 60,
    platform: Optional[str] = None,
) -> Path:
    from app.export_presets import (
        ffmpeg_encode_args,
        get_preset,
        normalize_platform,
    )

    ffmpeg = require_ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    info = probe_video(video)
    vw = int(info.get("width") or 720)
    audio = has_audio(video)

    tmp_dir = Path(tempfile.mkdtemp(prefix="mf_compose_"))
    try:
        inputs: List[str] = [ffmpeg, "-y", "-i", str(video)]
        filter_parts: List[str] = []
        v_in = "[0:v]"
        next_idx = 1

        if overlay_image is not None:
            inputs += ["-i", str(overlay_image)]
            filter_parts.append(
                f"[{next_idx}:v]scale=iw*{overlay_scale}:-1,format=rgba[ov{next_idx}]"
            )
            filter_parts.append(
                f"{v_in}[ov{next_idx}]overlay={overlay_x}:{overlay_y}:format=auto[v{next_idx}]"
            )
            v_in = f"[v{next_idx}]"
            next_idx += 1

        if subtitle.strip():
            sub_png = tmp_dir / "subtitle.png"
            render_subtitle_png(subtitle, vw, sub_png)
            inputs += ["-i", str(sub_png)]
            filter_parts.append(f"[{next_idx}:v]format=rgba[sub{next_idx}]")
            filter_parts.append(
                f"{v_in}[sub{next_idx}]overlay=(W-w)/2:H-h-36:format=auto[v{next_idx}]"
            )
            v_in = f"[v{next_idx}]"
            next_idx += 1

        plat = normalize_platform(platform) if platform else None
        if plat:
            p = get_preset(plat)
            last = v_in.strip("[]")
            filter_parts.append(
                f"[{last}]scale={p['width']}:{p['height']}:force_original_aspect_ratio=increase,"
                f"crop={p['width']}:{p['height']},fps={p['fps']},format=yuv420p[vout]"
            )
            v_in = "[vout]"
            filter_complex = ";".join(filter_parts)
            args = inputs + [
                "-t",
                str(max_seconds),
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
            ]
            if audio:
                args += ["-map", "0:a?", "-shortest"]
            args += ffmpeg_encode_args(p, str(output), has_audio=audio)
        else:
            if not filter_parts:
                filter_parts.append(f"{v_in}null[vout]")
                v_in = "[vout]"
            filter_complex = ";".join(filter_parts)
            args = inputs + [
                "-t",
                str(max_seconds),
                "-filter_complex",
                filter_complex,
                "-map",
                v_in,
            ]
            if audio:
                args += ["-map", "0:a?", "-c:a", "aac", "-b:a", "128k", "-shortest"]
            args += [
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(output),
            ]

        run_cmd(args, timeout=900)
        return output
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
