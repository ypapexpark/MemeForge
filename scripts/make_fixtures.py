#!/usr/bin/env python3
"""Generate small local fixtures for smoke tests (no external downloads)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
FIX.mkdir(parents=True, exist_ok=True)


def main() -> int:
    face = FIX / "sample_face.png"
    sticker = FIX / "sample_sticker.png"
    video = FIX / "sample_video.mp4"

    # Face-like oval on skin tone background (Haar often detects crude ovals poorly;
    # still useful for compose smoke. Face swap needs a real face for best results.)
    img = Image.new("RGB", (320, 400), (220, 180, 150))
    d = ImageDraw.Draw(img)
    d.ellipse((60, 40, 260, 300), fill=(240, 200, 170))
    d.ellipse((110, 120, 145, 155), fill=(40, 30, 30))
    d.ellipse((175, 120, 210, 155), fill=(40, 30, 30))
    d.arc((120, 180, 200, 250), 10, 170, fill=(120, 60, 60), width=4)
    img.save(face)

    st = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(st)
    d2.ellipse((16, 16, 240, 240), fill=(255, 210, 40, 255))
    d2.ellipse((70, 90, 110, 130), fill=(30, 30, 30, 255))
    d2.ellipse((146, 90, 186, 130), fill=(30, 30, 30, 255))
    d2.arc((80, 130, 176, 200), 20, 160, fill=(30, 30, 30, 255), width=6)
    st.save(sticker)

    # 2s color bars video via ffmpeg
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
    try:
        subprocess.run(cmd, check=True, capture_output=True)
    except FileNotFoundError:
        print("ffmpeg not found", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(e.stderr.decode() if e.stderr else e, file=sys.stderr)
        return 1

    print(f"Wrote {face}")
    print(f"Wrote {sticker}")
    print(f"Wrote {video}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
