from __future__ import annotations

import datetime as dt
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from models import BackgroundJob


class JobManager:
    """Thread-safe tracker for transfers, imports, exports, backups, dumps, and queries with JSON persistence."""

    def __init__(self, max_history: int = 100, data_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, BackgroundJob] = {}
        self._started_perf: dict[str, float] = {}
        self._cancelled: set[str] = set()
        self._max_history = max_history
        self._path = (data_dir / "jobs.json") if data_dir else None
        if self._path:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._load()

    def _load(self) -> None:
        if not self._path or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception:
            return
        changed = False
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        for item in raw if isinstance(raw, list) else []:
            try:
                job = BackgroundJob.model_validate(item)
                if job.status in ("running", "queued"):
                    job = job.model_copy(
                        update={
                            "status": "cancelled",
                            "detail": "Interrupted when app closed",
                            "finished_at": now_iso,
                        }
                    )
                    changed = True
                self._jobs[job.id] = job
            except Exception:
                continue
        if changed:
            self._save_locked()

    def _save_locked(self) -> None:
        if not self._path:
            return
        try:
            ordered = sorted(self._jobs.values(), key=lambda j: j.started_at, reverse=True)[: self._max_history]
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps([j.model_dump(mode="json") for j in ordered], indent=2), encoding="utf-8")
            tmp.replace(self._path)
        except Exception:
            pass

    def create_job(
        self,
        kind: Literal["transfer", "excel_import", "sql_import", "query", "export", "backup", "dump", "task_list"],
        title: str,
        total_rows: int = 0,
        detail: str = "",
        query_id: str | None = None,
        task_kind: Literal["transfer", "export", "import", "backup", "dump"] | None = None,
        task_config: dict[str, Any] | None = None,
    ) -> BackgroundJob:
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        job = BackgroundJob(
            id=job_id,
            kind=kind,
            title=title,
            status="running",
            progress=0 if total_rows > 0 else -1,
            processed_rows=0,
            total_rows=total_rows,
            detail=detail,
            started_at=now_iso,
            query_id=query_id,
            task_kind=task_kind,
            task_config=task_config,
        )
        with self._lock:
            self._jobs[job_id] = job
            self._started_perf[job_id] = time.perf_counter()
            if len(self._jobs) > self._max_history:
                oldest = sorted(self._jobs.values(), key=lambda j: j.started_at)
                for old in oldest[: len(self._jobs) - self._max_history]:
                    if old.status != "running":
                        self._jobs.pop(old.id, None)
                        self._started_perf.pop(old.id, None)
                        self._cancelled.discard(old.id)
            self._save_locked()
        return job

    def update_job(
        self,
        job_id: str,
        *,
        processed_rows: int | None = None,
        total_rows: int | None = None,
        progress: int | None = None,
        detail: str | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            if total_rows is not None:
                job.total_rows = total_rows
            if processed_rows is not None:
                job.processed_rows = processed_rows
            if progress is not None:
                job.progress = progress
            elif job.total_rows > 0:
                job.progress = min(100, int((job.processed_rows / job.total_rows) * 100))
            if detail is not None:
                job.detail = detail
            started = self._started_perf.get(job_id)
            if started is not None:
                job.duration_ms = int((time.perf_counter() - started) * 1000)

    def complete_job(self, job_id: str, detail: str = "Completed", processed_rows: int | None = None) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            if processed_rows is not None:
                job.processed_rows = processed_rows
                if job.total_rows < processed_rows:
                    job.total_rows = processed_rows
            job.status = "completed"
            job.progress = 100
            job.detail = detail
            job.finished_at = dt.datetime.now(dt.timezone.utc).isoformat()
            started = self._started_perf.get(job_id)
            if started is not None:
                job.duration_ms = int((time.perf_counter() - started) * 1000)
            self._save_locked()

    def fail_job(self, job_id: str, error: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return
            job.status = "cancelled" if job_id in self._cancelled else "failed"
            job.detail = error
            job.finished_at = dt.datetime.now(dt.timezone.utc).isoformat()
            started = self._started_perf.get(job_id)
            if started is not None:
                job.duration_ms = int((time.perf_counter() - started) * 1000)
            self._save_locked()

    def request_cancel(self, job_id: str) -> BackgroundJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            self._cancelled.add(job_id)
            if job.status == "running":
                job.detail = "Cancelling..."
            return job

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._cancelled

    def list_jobs(self) -> list[BackgroundJob]:
        now = time.perf_counter()
        with self._lock:
            out: list[BackgroundJob] = []
            for j in self._jobs.values():
                if j.status == "running":
                    started = self._started_perf.get(j.id)
                    if started is not None:
                        j.duration_ms = int((now - started) * 1000)
                out.append(j.model_copy())
            out.sort(key=lambda j: j.started_at, reverse=True)
            return out

    def clear_finished(self) -> int:
        with self._lock:
            to_remove = [jid for jid, j in self._jobs.items() if j.status != "running"]
            for jid in to_remove:
                self._jobs.pop(jid, None)
                self._started_perf.pop(jid, None)
                self._cancelled.discard(jid)
            self._save_locked()
            return len(to_remove)
