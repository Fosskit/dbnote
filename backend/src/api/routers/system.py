from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api.deps import (
    _job_manager,
    _query_service,
    _workspace_store,
)
from core.updater import apply_downloaded_update, check_for_update, download_update_installer, get_system_info
from models import (
    BackgroundJob,
    WorkspaceState,
)

router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": "0.1.0"}



@router.get("/api/jobs", response_model=list[BackgroundJob])
def list_background_jobs() -> list[BackgroundJob]:
    return _job_manager.list_jobs()


@router.get("/api/workspace", response_model=WorkspaceState)
def get_workspace() -> WorkspaceState:
    return _workspace_store.load()


@router.put("/api/workspace", response_model=WorkspaceState)
def save_workspace(patch: dict[str, Any]) -> WorkspaceState:
    return _workspace_store.update(patch)


class DownloadUpdateRequest(BaseModel):
    downloadUrl: str
    assetName: str
    sha256: str | None = None


class ApplyUpdateRequest(BaseModel):
    installerPath: str


@router.get("/api/system/version")
def system_version() -> dict[str, Any]:
    return get_system_info()


@router.get("/api/system/check-update")
async def system_check_update(channel: str = Query("beta")) -> dict[str, Any]:
    ch = "stable" if channel == "stable" else "beta"
    return await check_for_update(channel=ch)  # type: ignore[arg-type]


@router.post("/api/system/download-update")
async def system_download_update(req: DownloadUpdateRequest) -> dict[str, str]:
    path = await download_update_installer(req.downloadUrl, req.assetName, req.sha256, _job_manager)
    return {"installerPath": str(path)}


@router.post("/api/system/apply-update")
def system_apply_update(req: ApplyUpdateRequest) -> dict[str, Any]:
    return apply_downloaded_update(Path(req.installerPath))


@router.post("/api/jobs/{job_id}/cancel")
def cancel_background_job(job_id: str) -> dict[str, bool]:
    job = _job_manager.request_cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.query_id:
        _query_service.cancel(job.query_id)
    return {"ok": True}


@router.delete("/api/jobs/finished")
def clear_finished_jobs() -> dict[str, int]:
    return {"removed": _job_manager.clear_finished()}


