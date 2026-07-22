"""Generate tiny local fixtures for Mac web testing (no network)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Dict

from PIL import Image, ImageDraw

from app.config import Settings, get_settings


def ensure_fixtures(settings: Settings | None = None) -> Dict[str, Path]:
    settings = settings or get_settings()
    fix = settings.fixtures_path
    fix.mkdir(parents=True, exist_ok=True)

    face = fix / "sample_face.png"
    sticker = fix / "sample_sticker.png"
    video = fix / "sample_video.mp4"

    if not face.exists():
        img = Image.new("RGB", (320, 400), (220, 180, 150))
        d = ImageDraw.Draw(img)
        d.ellipse((60, 40, 260, 300), fill=(240, 200, 170))
        d.ellipse((110, 120, 145, 155), fill=(40, 30, 30))
        d.ellipse((175, 120, 210, 155), fill=(40, 30, 30))
        d.arc((120, 180, 200, 250), 10, 170, fill=(120, 60, 60), width=4)
        img.save(face)

    if not sticker.exists():
        st = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(st)
        d2.ellipse((16, 16, 240, 240), fill=(255, 210, 40, 255))
        d2.ellipse((70, 90, 110, 130), fill=(30, 30, 30, 255))
        d2.ellipse((146, 90, 186, 130), fill=(30, 30, 30, 255))
        d2.arc((80, 130, 176, 200), 20, 160, fill=(30, 30, 30, 255), width=6)
        st.save(sticker)

    if not video.exists():
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(video),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg fixture failed: {(proc.stderr or '')[-500:]}")

    return {"face": face, "sticker": sticker, "video": video}
