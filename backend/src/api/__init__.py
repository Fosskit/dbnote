from __future__ import annotations

import asyncio
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.deps import (
    DATA_DIR,
    _conn_store,
    _driver_manager,
    _job_manager,
    _notebook_store,
    _query_service,
    _query_store,
    _sql_file_store,
    _task_store,
    _tx_manager,
    _workspace_store,
)
from api.routers import ALL_ROUTERS
from api.routers.tools import _auto_execute_loop
from core.version import APP_NAME, APP_VERSION

app = FastAPI(title=f"{APP_NAME} API", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for _router in ALL_ROUTERS:
    app.include_router(_router)


@app.on_event("startup")
async def _start_task_scheduler() -> None:
    asyncio.create_task(_auto_execute_loop())


def mount_frontend_dist(dist_dir: Path | None = None) -> None:
    resolved = dist_dir or Path(os.environ.get("DBNOTE_FRONTEND_DIST", "frontend/dist"))
    index_file = resolved / "index.html"
    if not index_file.is_file():
        return
    assets_dir = resolved / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    resolved_root = resolved.resolve()

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (resolved_root / full_path).resolve()
        if full_path and candidate.is_relative_to(resolved_root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_file, headers={"Cache-Control": "no-store"})


mount_frontend_dist()
