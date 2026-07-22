from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import db, jobs
from app.config import Settings, get_settings
from app.security import (
    kind_for_ext,
    require_access,
    require_loopback_local,
    resolve_under,
    safe_store_name,
    sanitize_original_filename,
    validate_magic,
)

router = APIRouter(prefix="/api")


class JobCreateBody(BaseModel):
    job_type: str = Field(..., pattern="^(compose|face_swap|image_gen|pipeline)$")
    video_file: Optional[str] = None
    face_file: Optional[str] = None
    # Multiple identity photos (preferred for multi-person). Order = left→right slots.
    face_files: Optional[List[str]] = None
    image_file: Optional[str] = None
    prompt: Optional[str] = None
    command: Optional[str] = None
    subtitle: Optional[str] = None
    position: Optional[str] = "top_right"
    overlay_scale: Optional[float] = 0.28
    # Social export: instagram | tiktok | youtube_shorts | youtube
    # (legacy studio|balanced|draft still accepted → mapped server-side)
    quality: Optional[str] = Field(
        default="instagram",
        pattern="^(instagram|tiktok|youtube_shorts|youtube|studio|balanced|draft)$",
    )
    # largest | all | slots (left→right multi identity)
    face_target_mode: Optional[str] = Field(
        default="largest",
        pattern="^(largest|all|everyone|all_faces|multi|slots|by_position|ltr|multi_slot|multi_identity)$",
    )
    # How many people you plan to map (UI); also caps slot matching
    person_count: Optional[int] = Field(default=1, ge=1, le=4)
    max_faces: Optional[int] = Field(default=6, ge=1, le=8)


@router.get("/health")
async def health(settings: Settings = Depends(require_access)) -> Dict[str, Any]:
    from app.workers.face_engines import list_engines, resolve_engine_name

    return {
        "ok": True,
        "app": settings.app_name,
        "mode": settings.app_mode,
        "image_gen_enabled": settings.image_gen_enabled,
        "max_upload_mb": settings.max_upload_mb,
        "max_video_seconds": settings.max_video_seconds,
        "face_engines": list_engines(),
        "face_engine_active": resolve_engine_name(settings),
        "face_swap_quality": settings.face_swap_quality,
    }


@router.get("/config/public")
async def public_config(request: Request) -> Dict[str, Any]:
    """Non-sensitive bootstrap info for the web UI."""
    from app.workers.face_engines import list_engines, resolve_engine_name
    from app.security import client_is_loopback

    settings = get_settings()
    open_free = settings.is_open_free
    return {
        "app": settings.app_name,
        "tagline": settings.app_tagline,
        "mode": settings.app_mode,
        "access_mode": "open_free" if open_free else "token",
        "needs_token": not open_free,
        "is_open_free": open_free,
        "local_bootstrap_available": bool(
            settings.local_bootstrap_enabled and client_is_loopback(request)
        ),
        "platform_phase": "open_free_web" if open_free else "web_local_first",
        "image_gen_enabled": settings.image_gen_enabled,
        "face_engines": list_engines(),
        "face_engine_active": resolve_engine_name(settings),
        "export_presets": __import__(
            "app.export_presets", fromlist=["list_presets_public"]
        ).list_presets_public(),
        "features": [
            "identity_transfer",
            "photo_video_compose",
            "image_gen",
            "pipeline",
            "demo_compose",
            "social_export",
        ],
        "product_pillars": [
            "High-fidelity photo & video generation studio",
            "Photo + video compositing",
            "Photoreal face identity transfer from still photo onto video",
        ],
    }


@router.get("/local/bootstrap")
async def local_bootstrap(request: Request) -> Dict[str, Any]:
    """
    Mac localhost DX only: return access token so the browser can unlock without
    copy-pasting from the terminal.

    Security: loopback bind + loopback client + personal_free + ALLOW_LOCAL_BOOTSTRAP.
    Never enable this on a public bind address.
    """
    settings = get_settings()
    require_loopback_local(request, settings)
    return {
        "ok": True,
        "token": settings.app_access_token,
        "mode": settings.app_mode,
        "url": f"http://{settings.host}:{settings.port}",
        "hint": "Token is only exposed on loopback personal_free. Do not bind 0.0.0.0 with this on.",
    }


@router.post("/demo/compose")
@router.post("/local/demo/compose")  # alias (older UI)
async def demo_compose(
    request: Request,
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    """
    One-click sample compose for new users.
    - open_free: anyone (rate-limited)
    - token mode: any authenticated user
    """
    from app.local_fixtures import ensure_fixtures

    paths = ensure_fixtures(settings)
    video_src = Path(paths["video"])
    image_src = Path(paths["sticker"])

    def _copy_fixture(src: Path) -> str:
        ext = src.suffix.lower()
        name = f"{uuid4().hex}{ext}"
        dest = settings.uploads_path / name
        shutil.copy2(src, dest)
        validate_magic(dest, ext)
        return name

    video_file = _copy_fixture(video_src)
    image_file = _copy_fixture(image_src)

    try:
        job = await jobs.enqueue_job(
            "compose",
            {
                "video_file": video_file,
                "image_file": image_file,
                "subtitle": "MemeForge demo",
                "position": "top_right",
                "overlay_scale": 0.28,
                "quality": "instagram",
            },
        )
    except RuntimeError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    return {"ok": True, "job": job, "fixtures": {"video": video_file, "image": image_file}}


@router.post("/auth/check")
async def auth_check(settings: Settings = Depends(require_access)) -> Dict[str, Any]:
    return {"ok": True, "mode": settings.app_mode}


@router.post("/upload")
async def upload(
    file: UploadFile = File(...),
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    original = sanitize_original_filename(file.filename or "upload.bin")
    store_name = safe_store_name(original)
    dest = settings.uploads_path / store_name

    size = 0
    chunk_size = 1024 * 1024
    with dest.open("wb") as out:
        while True:
            chunk = await file.read(chunk_size)
            if not chunk:
                break
            size += len(chunk)
            if size > settings.max_upload_bytes:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb}MB limit.")
            out.write(chunk)

    try:
        validate_magic(dest, Path(store_name).suffix)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise

    ext = Path(store_name).suffix.lower()
    return {
        "file": store_name,
        "original_name": original,
        "size": size,
        "kind": kind_for_ext(ext),
        "url": f"/api/files/uploads/{store_name}",
    }


class AnalyzeBody(BaseModel):
    video_file: str
    max_samples: Optional[int] = Field(default=24, ge=8, le=48)


@router.post("/analyze/video")
async def analyze_video(
    body: AnalyzeBody,
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    """Estimate concurrent faces to guide multi-person photo slots."""
    from app.workers.video_analyze import analyze_video as run_analyze

    resolve_under(settings.uploads_path, body.video_file)
    try:
        # CPU-bound; run in thread so event loop stays responsive
        import asyncio

        result = await asyncio.to_thread(
            run_analyze,
            body.model_dump(),
            settings,
            None,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return result


@router.post("/jobs")
async def create_job(
    body: JobCreateBody,
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    req = body.model_dump()
    job_type = req.pop("job_type")

    # Validate referenced files exist when provided
    for key in ("video_file", "face_file", "image_file"):
        name = req.get(key)
        if name:
            resolve_under(settings.uploads_path, name)
    face_files = req.get("face_files") or []
    if isinstance(face_files, list):
        for name in face_files:
            if name:
                resolve_under(settings.uploads_path, str(name))

    if job_type == "compose" and not req.get("video_file"):
        raise HTTPException(400, "compose requires video_file")
    if job_type == "face_swap":
        has_faces = bool(req.get("face_file")) or (
            isinstance(face_files, list) and any(face_files)
        )
        if not req.get("video_file") or not has_faces:
            raise HTTPException(400, "face_swap requires video_file and at least one face photo")
        # Normalize: ensure face_files list for workers
        if not face_files and req.get("face_file"):
            req["face_files"] = [req["face_file"]]
        elif face_files:
            req["face_files"] = [str(x) for x in face_files if x]
            if not req.get("face_file"):
                req["face_file"] = req["face_files"][0]
        n = len(req.get("face_files") or [])
        mode = (req.get("face_target_mode") or "").lower()
        if n >= 2 and mode in ("", "largest", "auto"):
            req["face_target_mode"] = "slots"
        if req.get("person_count") and int(req["person_count"]) >= 2 and n >= 2:
            req["face_target_mode"] = "slots"
            req["max_faces"] = max(int(req.get("max_faces") or n), n)
    if job_type == "image_gen" and not (req.get("prompt") or "").strip():
        raise HTTPException(400, "image_gen requires prompt")
    if job_type == "pipeline" and not (req.get("command") or "").strip():
        raise HTTPException(400, "pipeline requires command")

    try:
        job = await jobs.enqueue_job(job_type, req)
    except RuntimeError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    return job


@router.get("/jobs")
async def list_jobs(
    limit: int = 30,
    settings: Settings = Depends(require_access),
) -> List[Dict[str, Any]]:
    return db.list_jobs(limit=limit)


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: str,
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(
    job_id: str,
    settings: Settings = Depends(require_access),
) -> Dict[str, Any]:
    job = db.cancel_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.get("/files/uploads/{name}")
async def get_upload(name: str, settings: Settings = Depends(require_access)) -> FileResponse:
    path = resolve_under(settings.uploads_path, name)
    return FileResponse(path)


@router.get("/files/outputs/{name}")
async def get_output(name: str, settings: Settings = Depends(require_access)) -> FileResponse:
    path = resolve_under(settings.outputs_path, name)
    return FileResponse(path)
