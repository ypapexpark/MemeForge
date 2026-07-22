from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.config import get_settings

_lock = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    settings = get_settings()
    settings.ensure_dirs()
    conn = sqlite3.connect(str(settings.db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                job_type TEXT NOT NULL,
                status TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                request_json TEXT NOT NULL DEFAULT '{}',
                result_json TEXT NOT NULL DEFAULT '{}',
                error TEXT,
                cost_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
            """
        )


def create_job(
    job_id: str,
    job_type: str,
    request: Dict[str, Any],
    cost: Dict[str, Any],
) -> Dict[str, Any]:
    now = _utc_now()
    with _lock, db() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                id, job_type, status, progress, message,
                request_json, result_json, error, cost_json,
                created_at, updated_at
            ) VALUES (?, ?, 'queued', 0, 'Queued', ?, '{}', NULL, ?, ?, ?)
            """,
            (
                job_id,
                job_type,
                json.dumps(request, ensure_ascii=False),
                json.dumps(cost, ensure_ascii=False),
                now,
                now,
            ),
        )
    return get_job(job_id)  # type: ignore[return-value]


def update_job(
    job_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    message: Optional[str] = None,
    result: Optional[Dict[str, Any]] = None,
    error: Optional[str] = None,
    started: bool = False,
    finished: bool = False,
) -> None:
    fields: List[str] = ["updated_at = ?"]
    values: List[Any] = [_utc_now()]
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if progress is not None:
        fields.append("progress = ?")
        values.append(float(progress))
    if message is not None:
        fields.append("message = ?")
        values.append(message)
    if result is not None:
        fields.append("result_json = ?")
        values.append(json.dumps(result, ensure_ascii=False))
    if error is not None:
        fields.append("error = ?")
        values.append(error)
    if started:
        fields.append("started_at = ?")
        values.append(_utc_now())
    if finished:
        fields.append("finished_at = ?")
        values.append(_utc_now())
    values.append(job_id)
    with _lock, db() as conn:
        conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?", values)


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    with db() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return None
    return _row_to_job(row)


def list_jobs(limit: int = 30) -> List[Dict[str, Any]]:
    limit = max(1, min(limit, 100))
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [_row_to_job(r) for r in rows]


def count_active_jobs() -> int:
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()
    return int(row["c"] if row else 0)


def cancel_job(job_id: str) -> Optional[Dict[str, Any]]:
    """
    Cancel a queued job immediately, or mark a running job as cancelled
    (worker cooperative check). Already finished jobs are unchanged.
    """
    job = get_job(job_id)
    if not job:
        return None
    if job["status"] in ("succeeded", "failed", "cancelled"):
        return job
    update_job(
        job_id,
        status="cancelled",
        progress=1.0,
        message="Cancelled",
        finished=True,
    )
    return get_job(job_id)


def is_cancelled(job_id: str) -> bool:
    job = get_job(job_id)
    return bool(job and job["status"] == "cancelled")


def _row_to_job(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "job_type": row["job_type"],
        "status": row["status"],
        "progress": row["progress"],
        "message": row["message"],
        "request": json.loads(row["request_json"] or "{}"),
        "result": json.loads(row["result_json"] or "{}"),
        "error": row["error"],
        "cost": json.loads(row["cost_json"] or "{}"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }
