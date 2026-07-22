from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Callable, Dict
from uuid import uuid4

import httpx

from app.config import Settings


ProgressCb = Callable[[float, str], None]


def run(request: Dict[str, Any], settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    prompt = (request.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    if len(prompt) > 1200:
        raise ValueError("prompt too long (max 1200 chars)")

    # Light prompt hardening for personal tool
    banned = ["child", "minor", "underage", "loli", "shota"]
    low = prompt.lower()
    if any(b in low for b in banned):
        raise ValueError("Prompt blocked by safety filter.")

    if not settings.image_gen_enabled:
        # Offline placeholder so the app still works without API keys
        progress(0.2, "No API key — generating local placeholder…")
        return _placeholder(prompt, settings, progress)

    progress(0.15, "Calling image generation API…")
    if settings.image_gen_provider == "openai":
        return _openai_image(prompt, settings, progress)
    raise ValueError(f"Unsupported image_gen_provider: {settings.image_gen_provider}")


def _placeholder(prompt: str, settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    from PIL import Image, ImageDraw, ImageFont

    progress(0.5, "Drawing placeholder image…")
    img = Image.new("RGB", (1024, 1024), (18, 18, 28))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 40, 984, 984), outline=(120, 90, 255), width=4)
    title = "MemeForge · studio placeholder"
    draw.text((70, 80), title, fill=(220, 220, 255))
    # wrap prompt
    y = 160
    line = ""
    for word in prompt.split():
        test = (line + " " + word).strip()
        if len(test) > 40:
            draw.text((70, y), line, fill=(200, 200, 210))
            y += 36
            line = word
            if y > 900:
                break
        else:
            line = test
    if line and y <= 900:
        draw.text((70, y), line, fill=(200, 200, 210))
    draw.text((70, 940), "Set OPENAI_API_KEY for real generation", fill=(150, 150, 170))

    name = f"{uuid4().hex}_gen.png"
    path = settings.outputs_path / name
    img.save(path, format="PNG")
    progress(0.95, "Saved placeholder")
    return {
        "output_file": name,
        "output_url": f"/api/files/outputs/{name}",
        "provider": "placeholder",
        "prompt": prompt,
    }


def _openai_image(prompt: str, settings: Settings, progress: ProgressCb) -> Dict[str, Any]:
    # Uses Images API; model configurable.
    url = "https://api.openai.com/v1/images/generations"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.openai_image_model,
        "prompt": prompt,
        "size": "1024x1024",
    }
    # Some models use different fields; keep minimal.
    with httpx.Client(timeout=120.0) as client:
        r = client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            # Fallback older response style / model
            payload = {
                "model": "dall-e-3",
                "prompt": prompt,
                "size": "1024x1024",
                "response_format": "b64_json",
                "n": 1,
            }
            r = client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"Image API error {r.status_code}: {r.text[:500]}")
        data = r.json()

    progress(0.7, "Saving image…")
    item = (data.get("data") or [None])[0]
    if not item:
        raise RuntimeError("Image API returned empty data.")

    name = f"{uuid4().hex}_gen.png"
    path = settings.outputs_path / name

    if item.get("b64_json"):
        raw = base64.b64decode(item["b64_json"])
        path.write_bytes(raw)
    elif item.get("url"):
        with httpx.Client(timeout=120.0) as client:
            img = client.get(item["url"])
            img.raise_for_status()
            path.write_bytes(img.content)
    else:
        raise RuntimeError("Image API response missing b64_json/url.")

    progress(0.95, "Saved")
    return {
        "output_file": name,
        "output_url": f"/api/files/outputs/{name}",
        "provider": "openai",
        "prompt": prompt,
    }
