"""
Download and pin face-swap models into the project data dir.

Security notes (security engineer):
- Only allowlisted HTTPS URLs (no user-controlled download targets)
- Write only under settings.models_path
- Optional SHA256 verify when known
- Never execute downloaded files — ONNX inference only via onnxruntime
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional

import httpx

from app.config import Settings

# Allowlisted model artifacts only.
INSWAPPER_NAME = "inswapper_128.onnx"
INSWAPPER_URL = (
    "https://huggingface.co/ezioruan/inswapper_128.onnx/resolve/main/inswapper_128.onnx"
)
# Published checksum for this community-shared inswapper (optional integrity gate).
# If verification fails we refuse to use the file.
INSWAPPER_SHA256 = None  # set when you pin a known-good hash in production


def models_root(settings: Settings) -> Path:
    root = settings.models_path
    root.mkdir(parents=True, exist_ok=True)
    return root


def insightface_root(settings: Settings) -> Path:
    p = models_root(settings) / "insightface"
    p.mkdir(parents=True, exist_ok=True)
    return p


def inswapper_path(settings: Settings) -> Path:
    return models_root(settings) / INSWAPPER_NAME


def _sha256_file(path: Path, limit: Optional[int] = None) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        remaining = limit
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
                if remaining <= 0:
                    break
    return h.hexdigest()


def ensure_inswapper(settings: Settings, progress=None) -> Path:
    dest = inswapper_path(settings)
    if dest.exists() and dest.stat().st_size > 1_000_000:
        if INSWAPPER_SHA256:
            digest = _sha256_file(dest)
            if digest != INSWAPPER_SHA256:
                dest.unlink(missing_ok=True)
                raise RuntimeError("inswapper model checksum mismatch — deleted unsafe file")
        return dest

    if progress:
        progress(0.04, "Downloading studio face model (one-time)…")

    tmp = dest.with_suffix(".partial")
    try:
        with httpx.stream(
            "GET",
            INSWAPPER_URL,
            follow_redirects=True,
            timeout=httpx.Timeout(120.0, connect=30.0),
            headers={"User-Agent": "MemeForge/0.3 (local studio; model bootstrap)"},
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Model download failed HTTP {resp.status_code}")
            # Basic host allowlist check after redirects
            host = (resp.url.host or "").lower()
            if not host.endswith("huggingface.co") and not host.endswith("hf.co"):
                raise RuntimeError(f"Refusing download from non-allowlisted host: {host}")

            total = int(resp.headers.get("content-length") or 0)
            written = 0
            with tmp.open("wb") as out:
                for chunk in resp.iter_bytes(1024 * 256):
                    out.write(chunk)
                    written += len(chunk)
                    if progress and total > 0 and written % (1024 * 1024 * 4) < 1024 * 256:
                        progress(
                            0.04 + 0.06 * min(1.0, written / total),
                            f"Downloading face model… {written // (1024 * 1024)}MB",
                        )

        if written < 1_000_000:
            raise RuntimeError("Downloaded model file too small — aborting")

        if INSWAPPER_SHA256:
            digest = _sha256_file(tmp)
            if digest != INSWAPPER_SHA256:
                tmp.unlink(missing_ok=True)
                raise RuntimeError("Downloaded model checksum mismatch")

        tmp.replace(dest)
    finally:
        if tmp.exists() and not dest.exists():
            tmp.unlink(missing_ok=True)
        elif tmp.exists() and dest.exists():
            tmp.unlink(missing_ok=True)

    return dest
