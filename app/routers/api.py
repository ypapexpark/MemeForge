from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import db, jobs
from app.config import Settings, get_settings
from app.security import (
    kind_for_ext,
    require_access,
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
    image_file: Optional[str] = None
    prompt: Optional[str] = None
    command: Optional[str] = None
    subtitle: Optional[str] = None
    position: Optional[str] = "top_right"
    overlay_scale: Optional[float] = 0.28
    # studio | balanced | draft — face identity quality tier
    quality: Optional[str] = Field(default="studio", pattern="^(studio|balanced|draft)$")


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
async def public_config() -> Dict[str, Any]:
    """Non-sensitive bootstrap info (token still required for real work)."""
    from app.workers.face_engines import list_engines, resolve_engine_name

    settings = get_settings()
    return {
        "app": settings.app_name,
        "tagline": settings.app_tagline,
        "mode": settings.app_mode,
        "needs_token": True,
        "image_gen_enabled": settings.image_gen_enabled,
        "face_engines": list_engines(),
        "face_engine_active": resolve_engine_name(settings),
        "features": [
            "identity_transfer",
            "photo_video_compose",
            "image_gen",
            "pipeline",
        ],
        "product_pillars": [
            "High-fidelity photo & video generation studio",
            "Photo + video compositing",
            "Photoreal face identity transfer from still photo onto video",
        ],
    }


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

    if job_type == "compose" and not req.get("video_file"):
        raise HTTPException(400, "compose requires video_file")
    if job_type == "face_swap" and (not req.get("video_file") or not req.get("face_file")):
        raise HTTPException(400, "face_swap requires video_file and face_file")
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
