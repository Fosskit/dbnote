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


class SqlFileWriteRequest(BaseModel):
    path: str
    content: str = ""


class AttachFolderRequest(BaseModel):
    path: str
    name: str | None = None


@router.get("/api/sql-files", response_model=list[SqlFileNode])
def list_sql_files() -> list[SqlFileNode]:
    return _sql_file_store.list_tree()


@router.post("/api/sql-files/attach", response_model=AttachedFolder)
def attach_sql_folder(req: AttachFolderRequest) -> AttachedFolder:
    try:
        return _sql_file_store.attach_folder(req.path, req.name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/sql-files/attach")
def detach_sql_folder(root_id: str = Query(...)) -> dict[str, bool]:
    _sql_file_store.detach_folder(root_id)
    return {"ok": True}


@router.get("/api/sql-files/content")
def read_sql_file(path: str = Query(...)) -> dict[str, str]:
    try:
        return {"path": path, "content": _sql_file_store.read_file(path)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/sql-files/save")
def save_sql_file(req: SqlFileWriteRequest) -> dict[str, str]:
    return {"path": _sql_file_store.save_file(req.path, req.content)}


@router.post("/api/sql-files/folder")
def create_sql_folder(req: SqlFileWriteRequest) -> dict[str, str]:
    return {"path": _sql_file_store.create_folder(req.path)}


@router.delete("/api/sql-files")
def delete_sql_file(path: str = Query(...)) -> dict[str, bool]:
    _sql_file_store.delete_path(path)
    return {"ok": True}


@router.get("/api/queries", response_model=list[SavedQuery])
def list_queries() -> list[SavedQuery]:
    return _query_store.list_all()


@router.get("/api/search/content", response_model=list[ContentSearchMatch])
def search_content(q: str = Query(""), limit: int = Query(80, ge=1, le=200)) -> list[ContentSearchMatch]:
    needle = q.strip().lower()
    if not needle:
        return []
    results = _sql_file_store.search_content(q, limit=limit)
    if len(results) < limit:
        for qry in _query_store.list_all():
            for idx, line_text in enumerate(qry.sql.splitlines(), start=1):
                if needle in line_text.lower():
                    results.append(
                        ContentSearchMatch(
                            source="query",
                            id_or_path=qry.id,
                            title=qry.title,
                            line=idx,
                            snippet=line_text.strip()[:160],
                            connection_id=qry.connection_id,
                        )
                    )
                    if len(results) >= limit:
                        return results
    return results


@router.post("/api/queries", response_model=SavedQuery)
def save_query(query: SavedQuery) -> SavedQuery:
    return _query_store.save(query)


@router.delete("/api/queries/{query_id}")
def delete_query(query_id: str) -> dict[str, bool]:
    _query_store.delete(query_id)
    return {"ok": True}


@router.post("/api/sql/lint", response_model=list[SqlDiagnostic])
def lint_sql(req: SqlTextRequest) -> list[SqlDiagnostic]:
    return validate_sql_syntax(req.sql, req.driver)


@router.post("/api/sql/format")
def format_sql_endpoint(req: SqlTextRequest) -> dict[str, str]:
    try:
        return {"formatted": format_sql(req.sql, req.driver)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_SYSTEM_DBS = {"information_schema", "performance_schema", "mysql", "sys", "system"}



@router.post("/api/query", response_model=QueryResult)
async def execute_query(req: QueryRequest) -> QueryResult:
    snippet = " ".join(req.sql.strip().splitlines())[:48] or "SQL Query"
    job = _job_manager.create_job("query", f"Query: {snippet}", detail="Executing...", query_id=req.query_id)
    try:
        res = await _query_service.execute(req)
        _job_manager.complete_job(
            job.id,
            detail=f"{res.row_count:,} rows in {res.execution_time_ms} ms",
            processed_rows=res.row_count,
        )
        return res
    except DriverNotInstalledError as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise HTTPException(status_code=424, detail=str(exc)) from exc
    except PermissionError as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/query/cancel")
def cancel_query(req: CancelQueryRequest) -> dict[str, bool]:
    return {"cancelled": _query_service.cancel(req.query_id)}


