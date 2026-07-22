from __future__ import annotations

import asyncio
import traceback
from typing import Any, Dict, Optional
from uuid import uuid4

from app import db
from app.config import Settings, get_settings
from app.security import credits_policy
from app.workers import compose as compose_worker
from app.workers import face_swap as face_swap_worker
from app.workers import image_gen as image_gen_worker
from app.workers import pipeline as pipeline_worker

_queue: asyncio.Queue[str] | None = None
_worker_task: asyncio.Task | None = None
_sem: asyncio.Semaphore | None = None


def _get_queue() -> asyncio.Queue[str]:
    global _queue
    if _queue is None:
        _queue = asyncio.Queue()
    return _queue


def _get_sem(settings: Settings) -> asyncio.Semaphore:
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(max(1, settings.max_concurrent_jobs))
    return _sem


async def start_worker_loop() -> None:
    global _worker_task
    if _worker_task and not _worker_task.done():
        return
    _worker_task = asyncio.create_task(_worker_loop(), name="memeforge-worker")


async def stop_worker_loop() -> None:
    global _worker_task
    if _worker_task:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None


async def _worker_loop() -> None:
    settings = get_settings()
    q = _get_queue()
    sem = _get_sem(settings)
    while True:
        job_id = await q.get()
        try:
            async with sem:
                await _run_job(job_id, settings)
        finally:
            q.task_done()


async def enqueue_job(job_type: str, request: Dict[str, Any]) -> Dict[str, Any]:
    settings = get_settings()
    active = db.count_active_jobs()
    # Soft backpressure: allow some queue depth
    if active >= max(3, settings.max_concurrent_jobs * 5):
        raise RuntimeError("Too many jobs queued. Wait for current renders to finish.")

    job_id = uuid4().hex
    cost = credits_policy(settings, job_type)
    job = db.create_job(job_id, job_type, request, cost)
    await _get_queue().put(job_id)
    return job


async def _run_job(job_id: str, settings: Settings) -> None:
    job = db.get_job(job_id)
    if not job:
        return
    if job["status"] == "cancelled":
        return
    db.update_job(job_id, status="running", progress=0.02, message="Starting…", started=True)

    def progress(p: float, msg: str) -> None:
        if db.is_cancelled(job_id):
            raise RuntimeError("Job cancelled")
        db.update_job(job_id, progress=max(0.0, min(1.0, p)), message=msg)

    try:
        result = await asyncio.to_thread(
            _dispatch_sync,
            job["job_type"],
            job["request"],
            settings,
            progress,
        )
        if db.is_cancelled(job_id):
            return
        db.update_job(
            job_id,
            status="succeeded",
            progress=1.0,
            message="Done",
            result=result,
            finished=True,
        )
    except Exception as e:
        if "cancelled" in str(e).lower() or db.is_cancelled(job_id):
            db.update_job(
                job_id,
                status="cancelled",
                progress=1.0,
                message="Cancelled",
                finished=True,
            )
            return
        tb = traceback.format_exc(limit=8)
        db.update_job(
            job_id,
            status="failed",
            progress=1.0,
            message="Failed",
            error=f"{e}\n{tb}",
            finished=True,
        )


def _dispatch_sync(
    job_type: str,
    request: Dict[str, Any],
    settings: Settings,
    progress,
) -> Dict[str, Any]:
    if job_type == "compose":
        return compose_worker.run(request, settings, progress)
    if job_type == "face_swap":
        return face_swap_worker.run(request, settings, progress)
    if job_type == "image_gen":
        return image_gen_worker.run(request, settings, progress)
    if job_type == "pipeline":
        return pipeline_worker.run(request, settings, progress)
    raise ValueError(f"Unknown job type: {job_type}")
