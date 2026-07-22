from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict
from uuid import uuid4

from app.config import Settings
from app.export_presets import get_preset, normalize_platform
from app.security import resolve_under
from app.workers.ffmpeg_util import compose_overlay, probe_video


ProgressCb = Callable[[float, str], None]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    progress(0.05, "Validating inputs…")
    video_name = request.get("video_file")
    image_name = request.get("image_file")
    subtitle = (request.get("subtitle") or "").strip()
    overlay_scale = float(request.get("overlay_scale") or 0.28)
    position = (request.get("position") or "top_right").lower()
    platform = normalize_platform(
        request.get("quality") or settings.face_swap_quality or "instagram"
    )
    export = get_preset(platform)

    if not video_name:
        raise ValueError("video_file is required")

    video = resolve_under(settings.uploads_path, video_name)
    image = resolve_under(settings.uploads_path, image_name) if image_name else None

    info = probe_video(video)
    if info["duration"] and info["duration"] > settings.max_video_seconds + 1:
        # Will still truncate via -t, but warn in result
        pass

    pos_map = {
        "top_right": ("W-w-40", "40"),
        "top_left": ("40", "40"),
        "bottom_right": ("W-w-40", "H-h-40"),
        "bottom_left": ("40", "H-h-40"),
        "center": ("(W-w)/2", "(H-h)/2"),
    }
    ox, oy = pos_map.get(position, pos_map["top_right"])

    out_name = f"{uuid4().hex}_{platform}_compose.mp4"
    out_path = settings.outputs_path / out_name

    progress(0.2, f"합성 + {export['title']} 규격 인코딩…")
    compose_overlay(
        video=video,
        output=out_path,
        overlay_image=image,
        overlay_x=ox,
        overlay_y=oy,
        overlay_scale=max(0.08, min(overlay_scale, 0.8)),
        subtitle=subtitle,
        max_seconds=settings.max_video_seconds,
        platform=platform,
    )
    progress(0.95, "Finalizing…")
    return {
        "output_file": out_name,
        "output_url": f"/api/files/outputs/{out_name}",
        "duration_probed": info.get("duration"),
        "width": export["width"],
        "height": export["height"],
        "platform": platform,
        "output_resolution": f"{export['width']}x{export['height']}",
        "output_label": f"{export['title']} · {export['res_label']}",
        "quality": platform,
        "encode": {
            "codec": "h264",
            "crf": export["crf"],
            "audio": export["audio_br"],
            "fps": export["fps"],
            "aspect": export["aspect_label"],
        },
    }
