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


@router.get("/api/notebook/library", response_model=NotebookLibrary)
def load_notebook_library() -> NotebookLibrary:
    return _notebook_store.load_library()


@router.post("/api/notebook/notebooks", response_model=NotebookMeta)
def save_notebook(notebook: NotebookMeta) -> NotebookMeta:
    return _notebook_store.save_notebook(notebook)


@router.delete("/api/notebook/notebooks/{notebook_id}")
def delete_notebook(notebook_id: str) -> dict[str, bool]:
    _notebook_store.delete_notebook(notebook_id)
    return {"ok": True}


@router.get("/api/notebook/pages/{page_id}", response_model=NotebookPage | None)
def load_notebook_page(page_id: str) -> NotebookPage | None:
    return _notebook_store.load_page(page_id)


@router.post("/api/notebook/pages", response_model=NotebookPage)
def save_notebook_page(page: NotebookPage) -> NotebookPage:
    return _notebook_store.save_page(page)


@router.delete("/api/notebook/pages/{page_id}")
def delete_notebook_page(page_id: str) -> dict[str, bool]:
    _notebook_store.delete_page(page_id)
    return {"ok": True}


@router.get("/api/notebook/snapshots", response_model=list[SnapshotSummary])
def list_notebook_snapshots() -> list[SnapshotSummary]:
    return _notebook_store.list_snapshots()


@router.post("/api/notebook/snapshots", response_model=NotebookSnapshotMeta)
def save_notebook_snapshot(snapshot: NotebookSnapshot) -> NotebookSnapshotMeta:
    return _notebook_store.save_snapshot(snapshot)


@router.get("/api/notebook/snapshots/{snapshot_id}", response_model=NotebookSnapshot | None)
def load_notebook_snapshot_raw(snapshot_id: str) -> NotebookSnapshot | None:
    return _notebook_store.load_snapshot_raw(snapshot_id)


@router.get("/api/notebook/snapshots/{snapshot_id}/page", response_model=NotebookSnapshotPage | None)
def load_notebook_snapshot_page(
    snapshot_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> NotebookSnapshotPage | None:
    return _notebook_store.load_snapshot_page(snapshot_id, offset=offset, limit=limit)


@router.delete("/api/notebook/snapshots/{snapshot_id}")
def delete_notebook_snapshot(snapshot_id: str) -> dict[str, bool]:
    _notebook_store.delete_snapshot(snapshot_id)
    return {"ok": True}


# --- Tools, Saved Tasks & Task Lists ---


