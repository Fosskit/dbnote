from __future__ import annotations

import asyncio
import datetime as dt
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api.deps import (
    DATA_DIR,
    _conn_store,
    _driver_manager,
    _job_manager,
    _notebook_store,
    _query_service,
    _query_store,
    _require_conn,
    _sql_file_store,
    _task_store,
    _tx_manager,
    _workspace_store,
)
from core.tool_runners import (
    execute_saved_task,
    execute_task_list,
    run_backup_tool,
    run_dump_tool,
    run_export_tool,
    run_multi_transfer,
)
from core.updater import apply_downloaded_update, check_for_update, download_update_installer, get_system_info
from drivers import (
    MAX_CONCURRENT_PER_CONNECTION,
    DriverNotInstalledError,
    cancel_queries_for_connection,
    list_active_leases,
    stream_transfer_table,
    test_connection,
    with_driver,
)
from formats.excel_import import (
    infer_column_type,
    preview_excel,
    read_excel_rows_for_import,
    sanitize_sql_identifier,
)
from models import (
    ActiveConnectionsSnapshot,
    ActiveSessionEntry,
    AttachedFolder,
    BackupToolRequest,
    BackgroundJob,
    CancelQueryRequest,
    ConnectionConfig,
    ConnectionGroup,
    ConnectionPoolSummary,
    ConnectionSchemaCache,
    ConnectionTestResult,
    ContentSearchMatch,
    DriverKind,
    DriverManifest,
    DriverStatus,
    DumpToolRequest,
    ExcelColumnSuggestion,
    ExcelImportRequest,
    ExcelImportResult,
    ExcelPreviewRequest,
    ExcelPreviewResponse,
    ExportToolRequest,
    InferColumnsRequest,
    MultiTransferRequest,
    NotebookLibrary,
    NotebookMeta,
    NotebookPage,
    NotebookSnapshot,
    NotebookSnapshotMeta,
    NotebookSnapshotPage,
    QueryRequest,
    QueryResult,
    RowsTransferRequest,
    SavedQuery,
    SavedTask,
    SavedTaskCreate,
    SavedTaskUpdate,
    SnapshotSummary,
    SqlDiagnostic,
    SqlFileNode,
    SqlTextRequest,
    TableAlterRequest,
    TableColumnInfo,
    TableDetails,
    TableMutationRequest,
    TableMutationResult,
    TableRowsPage,
    TableTransferRequest,
    TaskList,
    TaskListCreate,
    TaskListUpdate,
    TaskRunRequest,
    ToolRunResult,
    TransactionStatus,
    TransferResult,
    WorkspaceState,
)
from sql import format_sql, validate_sql_syntax

router = APIRouter()


def _spawn_background_tool(
    kind: str,
    title: str,
    coro_factory,
    total_rows: int = 1,
    task_kind: str | None = None,
    task_config: dict[str, Any] | None = None,
) -> ToolRunResult:
    job = _job_manager.create_job(
        kind,  # type: ignore[arg-type]
        title,
        total_rows=total_rows,
        detail="Queued...",
        task_kind=task_kind,  # type: ignore[arg-type]
        task_config=task_config,
    )

    async def _runner() -> None:
        try:
            res = await coro_factory(job.id)
            _job_manager.complete_job(job.id, detail=res.message, processed_rows=total_rows)
        except Exception as exc:
            _job_manager.fail_job(job.id, str(exc))

    asyncio.create_task(_runner())
    return ToolRunResult(job_id=job.id, status="running", message=f"Started in background: {title}")


@router.post("/api/tools/transfer", response_model=ToolRunResult)
async def tool_multi_transfer(req: MultiTransferRequest) -> ToolRunResult:
    if req.mode == "background":
        tgt = _require_conn(req.target_connection_id)
        if tgt.environment == "prod" and not req.allow_destructive:
            raise HTTPException(
                status_code=403,
                detail=f"Target connection '{tgt.name}' is Production. Confirm execution first.",
            )
        return _spawn_background_tool(
            "transfer",
            f"Transfer {len(req.tables)} table(s) -> {tgt.name}",
            lambda jid: run_multi_transfer(req, _require_conn, _job_manager, job_id=jid),
            total_rows=max(1, len(req.tables)),
            task_kind="transfer",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
    return await run_multi_transfer(req, _require_conn, _job_manager)


@router.post("/api/tools/export", response_model=ToolRunResult)
async def tool_export(req: ExportToolRequest) -> ToolRunResult:
    if req.mode == "background":
        return _spawn_background_tool(
            "export",
            f"Export ({req.format.upper()}) -> {Path(req.output_path).name}",
            lambda jid: run_export_tool(req, _require_conn, _job_manager, job_id=jid),
            total_rows=max(1, len(req.tables)),
            task_kind="export",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
    return await run_export_tool(req, _require_conn, _job_manager)


@router.post("/api/tools/backup", response_model=ToolRunResult)
async def tool_backup(req: BackupToolRequest) -> ToolRunResult:
    if req.mode == "background":
        conn = _require_conn(req.connection_id)
        return _spawn_background_tool(
            "backup",
            f"Backup {conn.name} -> {Path(req.output_path).name}",
            lambda jid: run_backup_tool(req, _require_conn, _job_manager, job_id=jid),
            total_rows=max(1, len(req.tables)),
            task_kind="backup",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
    return await run_backup_tool(req, _require_conn, _job_manager)


@router.post("/api/tools/dump", response_model=ToolRunResult)
async def tool_dump(req: DumpToolRequest) -> ToolRunResult:
    if req.mode == "background":
        conn = _require_conn(req.connection_id)
        return _spawn_background_tool(
            "dump",
            f"Dump {conn.name} -> {Path(req.output_path).name}",
            lambda jid: run_dump_tool(req, _require_conn, _job_manager, job_id=jid),
            total_rows=max(1, len(req.tables)),
            task_kind="dump",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
    return await run_dump_tool(req, _require_conn, _job_manager)


@router.get("/api/tasks", response_model=list[SavedTask])
def list_saved_tasks() -> list[SavedTask]:
    return _task_store.list_tasks()


@router.post("/api/tasks", response_model=SavedTask)
def create_saved_task(req: SavedTaskCreate) -> SavedTask:
    return _task_store.create_task(req)


@router.put("/api/tasks/{task_id}", response_model=SavedTask)
def update_saved_task(task_id: str, req: SavedTaskUpdate) -> SavedTask:
    updated = _task_store.update_task(task_id, req)
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found")
    return updated


@router.delete("/api/tasks/{task_id}")
def delete_saved_task(task_id: str) -> dict[str, bool]:
    if not _task_store.delete_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True}


@router.post("/api/tasks/{task_id}/run", response_model=ToolRunResult)
async def run_saved_task_endpoint(task_id: str, req: TaskRunRequest | None = None) -> ToolRunResult:
    task = _task_store.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    mode = (req.mode if req and req.mode else task.execution_mode) or "background"
    allow_destructive = bool(req.allow_destructive) if req else False
    job_kind = "excel_import" if task.kind == "import" else task.kind
    if mode == "background":
        return _spawn_background_tool(
            job_kind,
            f"Task: {task.name}",
            lambda jid: execute_saved_task(
                task,
                _require_conn,
                _job_manager,
                _task_store,
                allow_destructive=allow_destructive,
                job_id=jid,
            ),
            total_rows=1,
        )
    return await execute_saved_task(
        task,
        _require_conn,
        _job_manager,
        _task_store,
        allow_destructive=allow_destructive,
    )


@router.get("/api/task-lists", response_model=list[TaskList])
def list_task_lists() -> list[TaskList]:
    return _task_store.list_task_lists()


@router.post("/api/task-lists", response_model=TaskList)
def create_task_list(req: TaskListCreate) -> TaskList:
    return _task_store.create_task_list(req)


@router.put("/api/task-lists/{list_id}", response_model=TaskList)
def update_task_list(list_id: str, req: TaskListUpdate) -> TaskList:
    updated = _task_store.update_task_list(list_id, req)
    if not updated:
        raise HTTPException(status_code=404, detail="Task list not found")
    return updated


@router.delete("/api/task-lists/{list_id}")
def delete_task_list(list_id: str) -> dict[str, bool]:
    if not _task_store.delete_task_list(list_id):
        raise HTTPException(status_code=404, detail="Task list not found")
    return {"ok": True}


@router.post("/api/task-lists/{list_id}/run", response_model=ToolRunResult)
async def run_task_list_endpoint(list_id: str, req: TaskRunRequest | None = None) -> ToolRunResult:
    tl = _task_store.get_task_list(list_id)
    if not tl:
        raise HTTPException(status_code=404, detail="Task list not found")
    mode = (req.mode if req and req.mode else tl.execution_mode) or "background"
    allow_destructive = bool(req.allow_destructive) if req else False
    enabled_count = max(1, sum(1 for s in tl.steps if s.enabled))
    if mode == "background":
        return _spawn_background_tool(
            "task_list",
            f"Task List: {tl.name}",
            lambda jid: execute_task_list(
                tl,
                _require_conn,
                _job_manager,
                _task_store,
                allow_destructive=allow_destructive,
                job_id=jid,
            ),
            total_rows=enabled_count,
        )
    return await execute_task_list(
        tl,
        _require_conn,
        _job_manager,
        _task_store,
        allow_destructive=allow_destructive,
    )


def _cron_field_matches(expr: str, value: int, min_v: int, max_v: int, *, allow_seven_as_zero: bool = False) -> bool:
    for part in expr.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            base, step_s = part.split("/", 1)
            try:
                step = max(1, int(step_s))
            except ValueError:
                continue
        else:
            base = part
        if base == "*":
            if (value - min_v) % step == 0:
                return True
        elif "-" in base:
            try:
                lo_s, hi_s = base.split("-", 1)
                lo, hi = int(lo_s), int(hi_s)
                if allow_seven_as_zero and value == 0 and hi == 7:
                    return True
                if lo <= value <= hi and (value - lo) % step == 0:
                    return True
            except ValueError:
                continue
        else:
            try:
                num = int(base)
                if allow_seven_as_zero and num == 7:
                    num = 0
                if num == value:
                    return True
            except ValueError:
                continue
    return False


def _is_schedule_due(cfg: Any, last_run_at: str | None, now_local: dt.datetime, now_utc: dt.datetime) -> bool:
    if not cfg.enabled or cfg.schedule_type in ("manual", "startup"):
        return False

    if cfg.schedule_type == "interval":
        mins = max(1, int(cfg.interval_minutes or 60))
        if not last_run_at:
            return True
        try:
            last = dt.datetime.fromisoformat(last_run_at)
            return (now_utc - last).total_seconds() >= mins * 60
        except Exception:
            return True

    # Wall-clock schedules: fire at most once per matching minute
    if last_run_at:
        try:
            last_local = dt.datetime.fromisoformat(last_run_at).astimezone()
            if (
                last_local.year == now_local.year
                and last_local.month == now_local.month
                and last_local.day == now_local.day
                and last_local.hour == now_local.hour
                and last_local.minute == now_local.minute
            ):
                return False
        except Exception:
            pass

    if cfg.schedule_type == "daily":
        return now_local.hour == cfg.hour and now_local.minute == cfg.minute

    if cfg.schedule_type == "weekly":
        dow = (now_local.weekday() + 1) % 7  # 0=Sun..6=Sat
        days = cfg.days_of_week or []
        return dow in days and now_local.hour == cfg.hour and now_local.minute == cfg.minute

    if cfg.schedule_type == "monthly":
        days = cfg.days_of_month or []
        return now_local.day in days and now_local.hour == cfg.hour and now_local.minute == cfg.minute

    if cfg.schedule_type == "cron":
        fields = (cfg.cron_expression or "").strip().split()
        if len(fields) != 5:
            return False
        f_min, f_hour, f_dom, f_mon, f_dow = fields
        dow = (now_local.weekday() + 1) % 7
        return (
            _cron_field_matches(f_min, now_local.minute, 0, 59)
            and _cron_field_matches(f_hour, now_local.hour, 0, 23)
            and _cron_field_matches(f_dom, now_local.day, 1, 31)
            and _cron_field_matches(f_mon, now_local.month, 1, 12)
            and _cron_field_matches(f_dow, dow, 0, 6, allow_seven_as_zero=True)
        )

    return False


_running_scheduled: set[str] = set()


async def _run_scheduled_item(key: str, coro_factory) -> None:
    if key in _running_scheduled:
        return
    _running_scheduled.add(key)
    try:
        await coro_factory()
    except Exception:
        pass
    finally:
        _running_scheduled.discard(key)


async def _auto_execute_loop() -> None:
    # Run startup-enabled tasks/task-lists once after a short delay
    await asyncio.sleep(3)
    for task in _task_store.list_tasks():
        if task.auto_execute.enabled and task.auto_execute.schedule_type == "startup":
            asyncio.create_task(
                _run_scheduled_item(
                    f"task:{task.id}",
                    lambda t=task: execute_saved_task(
                        t, _require_conn, _job_manager, _task_store, allow_destructive=False
                    ),
                )
            )
    for tl in _task_store.list_task_lists():
        if tl.auto_execute.enabled and tl.auto_execute.schedule_type == "startup":
            asyncio.create_task(
                _run_scheduled_item(
                    f"list:{tl.id}",
                    lambda l=tl: execute_task_list(
                        l, _require_conn, _job_manager, _task_store, allow_destructive=False
                    ),
                )
            )

    # Periodic schedule check (every 20s so minute-precision cron/calendar schedules never miss)
    while True:
        await asyncio.sleep(20)
        now_utc = dt.datetime.now(dt.timezone.utc)
        now_local = dt.datetime.now().astimezone()
        for task in _task_store.list_tasks():
            if _is_schedule_due(task.auto_execute, task.last_run_at, now_local, now_utc):
                asyncio.create_task(
                    _run_scheduled_item(
                        f"task:{task.id}",
                        lambda t=task: execute_saved_task(
                            t, _require_conn, _job_manager, _task_store, allow_destructive=False
                        ),
                    )
                )
        for tl in _task_store.list_task_lists():
            if _is_schedule_due(tl.auto_execute, tl.last_run_at, now_local, now_utc):
                asyncio.create_task(
                    _run_scheduled_item(
                        f"list:{tl.id}",
                        lambda l=tl: execute_task_list(
                            l, _require_conn, _job_manager, _task_store, allow_destructive=False
                        ),
                    )
                )


