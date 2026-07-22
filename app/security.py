from __future__ import annotations

import hashlib
import hmac
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock
from typing import Deque, Dict, Optional
from uuid import uuid4

from fastapi import Header, HTTPException, Request, status

from app.config import Settings, get_settings

SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")

# Sniff common media magic bytes (not exhaustive; defense-in-depth with extension allowlist)
MAGIC_PREFIXES = {
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],
    "video/mp4": [b"\x00\x00\x00", b"ftyp"],  # ftyp checked separately
    "video/quicktime": [b"\x00\x00\x00", b"ftyp"],
    "video/webm": [b"\x1a\x45\xdf\xa3"],
}

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
ALLOWED_EXTS = IMAGE_EXTS | VIDEO_EXTS

EXT_TO_KIND = {
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".mp4": "video",
    ".mov": "video",
    ".webm": "video",
    ".m4v": "video",
}


class RateLimiter:
    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_sec: int = 60) -> None:
        now = time.time()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_sec:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Slow down and retry.",
                )
            q.append(now)


rate_limiter = RateLimiter()


def constant_time_token_match(provided: str, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


def client_is_loopback(request: Request) -> bool:
    """True only for direct loopback clients (not spoofable via Host header alone)."""
    host = (request.client.host if request.client else "") or ""
    return host in LOOPBACK_HOSTS


def require_loopback_local(request: Request, settings: Settings) -> None:
    """
    Local Mac DX gate:
    - server must bind loopback
    - allow_local_bootstrap + personal_free
    - client must be loopback
    """
    if not settings.local_bootstrap_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local bootstrap disabled (bind 127.0.0.1 + personal_free + ALLOW_LOCAL_BOOTSTRAP).",
        )
    if not client_is_loopback(request):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local bootstrap only allowed from this machine (loopback).",
        )


async def require_access(
    request: Request,
    x_access_token: Optional[str] = Header(default=None, alias="X-Access-Token"),
) -> Settings:
    """
    Auth gate:
    - require_access_token=False (open free): IP rate limit only, no token.
    - require_access_token=True: valid X-Access-Token required.
    """
    settings = get_settings()
    client = request.client.host if request.client else "unknown"
    token = x_access_token or request.cookies.get("mf_token") or ""

    if settings.is_open_free:
        rate_limiter.check(f"open:{client}", settings.rate_limit_per_minute)
        return settings

    if not constant_time_token_match(token, settings.app_access_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing access token.",
        )
    rate_limiter.check(f"{client}:{token[:8]}", settings.rate_limit_per_minute)
    return settings


def sanitize_original_filename(name: str) -> str:
    base = Path(name or "file").name
    base = SAFE_NAME_RE.sub("_", base).strip("._") or "file"
    return base[:120]


def safe_store_name(original: str) -> str:
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext or '(none)'}")
    return f"{uuid4().hex}{ext}"


def kind_for_ext(ext: str) -> str:
    return EXT_TO_KIND.get(ext.lower(), "unknown")


def validate_magic(path: Path, declared_ext: str) -> None:
    """Basic content sniffing to reduce extension spoofing."""
    data = path.read_bytes()[:32]
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload.")

    ext = declared_ext.lower()
    if ext in {".jpg", ".jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="File content is not a JPEG image.")
    elif ext == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="File content is not a PNG image.")
    elif ext == ".webp":
        if not (data.startswith(b"RIFF") and b"WEBP" in data[:16]):
            raise HTTPException(status_code=400, detail="File content is not a WEBP image.")
    elif ext in {".mp4", ".mov", ".m4v"}:
        # ISO BMFF: bytes 4..8 often 'ftyp'
        if b"ftyp" not in data[:64] and not data.startswith(b"\x00\x00\x00"):
            # Allow some cameras that write slightly differently; require ftyp nearby
            head = path.read_bytes()[:256]
            if b"ftyp" not in head:
                raise HTTPException(status_code=400, detail="File content is not an MP4/MOV video.")
    elif ext == ".webm":
        if not data.startswith(b"\x1a\x45\xdf\xa3"):
            raise HTTPException(status_code=400, detail="File content is not a WebM video.")


def resolve_under(base: Path, name: str) -> Path:
    """Prevent path traversal: only basename under base."""
    clean = Path(name).name
    if not clean or clean in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid file reference.")
    full = (base / clean).resolve()
    base_resolved = base.resolve()
    if not str(full).startswith(str(base_resolved) + "/") and full != base_resolved:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    if not full.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return full


def hash_file(path: Path, limit: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        remaining = limit
        while remaining > 0:
            chunk = f.read(min(65536, remaining))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()[:16]


def credits_policy(settings: Settings, job_type: str) -> dict:
    """
    personal_free: no debit.
    commercial_credits: reserved for future debit table.
    """
    unit_table = {
        "compose": 1,
        "face_swap": 5,
        "image_gen": 2,
        "pipeline": 6,
    }
    units = unit_table.get(job_type, 1)
    if settings.app_mode == "personal_free":
        return {
            "mode": "personal_free",
            "charged": False,
            "estimated_cost_units": units,
            "debited_units": 0,
        }
    # Future commercial path
    return {
        "mode": "commercial_credits",
        "charged": False,  # not implemented yet
        "estimated_cost_units": units,
        "debited_units": 0,
        "note": "Credit ledger not enabled yet; job allowed for migration testing only.",
    }
