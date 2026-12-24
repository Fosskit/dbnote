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


@router.post("/api/import/excel/preview", response_model=ExcelPreviewResponse)
def preview_excel_import(req: ExcelPreviewRequest) -> ExcelPreviewResponse:
    return preview_excel(
        content_base64=req.content_base64,
        sheet_name=req.sheet_name,
        has_header=req.has_header,
        driver=req.driver,
    )


@router.post("/api/import/excel/execute", response_model=ExcelImportResult)
async def execute_excel_import(req: ExcelImportRequest) -> ExcelImportResult:
    conn = _conn_store.get_connection_with_secret(req.connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    if conn.read_only:
        raise HTTPException(status_code=403, detail="Connection is read-only; Excel import is blocked.")
    if req.mode == "create":
        indices = [c.source_index for c in req.new_columns if c.include and c.target_name.strip()]
    else:
        indices = [m.source_index for m in req.mappings if m.target_column.strip()]
    if not indices:
        raise HTTPException(status_code=400, detail="Select or map at least one column.")
    rows = read_excel_rows_for_import(
        content_base64=req.content_base64,
        sheet_name=req.sheet_name,
        has_header=req.has_header,
        source_indices=indices,
    )
    job = _job_manager.create_job(
        "excel_import",
        f"Import {req.filename} -> {req.table_name}",
        total_rows=len(rows),
        detail="Preparing import...",
    )
    effective_conn = conn.model_copy(update={"database": req.database}) if req.database else conn
    try:
        inserted, ddl = await with_driver(
            effective_conn,
            lambda drv: drv.transfer_tabular(
                table_name=req.table_name,
                database=req.database,
                strategy="create" if req.mode == "create" else "append",
                auto_id_pk=req.auto_id_pk,
                new_columns=req.new_columns,
                mappings=req.mappings,
                rows=rows,
                batch_size=req.batch_size,
                on_progress=lambda p, msg: _job_manager.update_job(job.id, processed_rows=p, detail=msg),
                is_cancelled=lambda: _job_manager.is_cancelled(job.id),
            ),
            operation="excel_import",
        )
        _job_manager.complete_job(job.id, detail=f"Imported {inserted:,} rows", processed_rows=inserted)
        return ExcelImportResult(
            table_name=req.table_name,
            created_table=req.mode == "create",
            inserted_rows=inserted,
            ddl=ddl,
        )
    except Exception as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise


@router.post("/api/transfer/infer-columns", response_model=list[ExcelColumnSuggestion])
def infer_transfer_columns(req: InferColumnsRequest) -> list[ExcelColumnSuggestion]:
    used: set[str] = set()
    suggestions: list[ExcelColumnSuggestion] = []
    sample_rows = req.rows[:500]
    for idx, col_name in enumerate(req.columns):
        base = sanitize_sql_identifier(col_name, f"col_{idx + 1}")
        target = base
        suffix = 2
        while target in used:
            target = f"{base}_{suffix}"
            suffix += 1
        used.add(target)
        col_vals = [r[idx] if idx < len(r) else None for r in sample_rows]
        inferred, nullable = infer_column_type(col_vals, req.driver)
        samples = [str(v) for v in col_vals if v is not None][:3]
        suggestions.append(
            ExcelColumnSuggestion(
                source_index=idx,
                source_name=col_name,
                target_name=target,
                inferred_type=inferred,
                nullable=nullable,
                sample_values=samples,
            )
        )
    return suggestions


@router.post("/api/transfer/rows", response_model=TransferResult)
async def transfer_rows_endpoint(req: RowsTransferRequest) -> TransferResult:
    conn = _conn_store.get_connection_with_secret(req.target_connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Target connection not found")
    if conn.read_only:
        raise HTTPException(status_code=403, detail="Target connection is read-only.")

    is_create = req.strategy in ("create", "drop_create")
    indices = (
        [c.source_index for c in req.new_columns if c.include and c.target_name.strip()]
        if is_create
        else [m.source_index for m in req.mappings if m.target_column.strip()]
    )
    if not indices:
        raise HTTPException(status_code=400, detail="Select or map at least one column.")

    projected = [[r[idx] if idx < len(r) else None for idx in indices] for r in req.rows]
    job = _job_manager.create_job(
        "export",
        f"Export Result -> {req.target_database or conn.database or ''}.{req.target_table}".lstrip("."),
        total_rows=len(projected),
        detail="Starting export...",
    )
    effective_conn = conn.model_copy(update={"database": req.target_database}) if req.target_database else conn
    try:
        inserted, ddl = await with_driver(
            effective_conn,
            lambda drv: drv.transfer_tabular(
                table_name=req.target_table,
                database=req.target_database,
                strategy=req.strategy,
                auto_id_pk=req.auto_id_pk,
                new_columns=req.new_columns,
                mappings=req.mappings,
                rows=projected,
                batch_size=req.batch_size,
                on_progress=lambda p, msg: _job_manager.update_job(job.id, processed_rows=p, detail=msg),
                is_cancelled=lambda: _job_manager.is_cancelled(job.id),
            ),
            operation="export",
        )
        _job_manager.complete_job(job.id, detail=f"Exported {inserted:,} rows", processed_rows=inserted)
        return TransferResult(
            job_id=job.id,
            table_name=req.target_table,
            strategy=req.strategy,
            inserted_rows=inserted,
            ddl=ddl,
        )
    except Exception as exc:
        _job_manager.fail_job(job.id, str(exc))
        raise


@router.post("/api/transfer/table", response_model=TransferResult)
async def transfer_table_endpoint(req: TableTransferRequest) -> TransferResult:
    src_conn = _conn_store.get_connection_with_secret(req.source_connection_id)
    if not src_conn:
        raise HTTPException(status_code=404, detail="Source connection not found")
    tgt_conn = _conn_store.get_connection_with_secret(req.target_connection_id)
    if not tgt_conn:
        raise HTTPException(status_code=404, detail="Target connection not found")
    if tgt_conn.read_only:
        raise HTTPException(status_code=403, detail="Target connection is read-only.")

    is_create = req.strategy in ("create", "drop_create")
    indices = (
        [c.source_index for c in req.new_columns if c.include and c.target_name.strip()]
        if is_create
        else [m.source_index for m in req.mappings if m.target_column.strip()]
    )
    if not indices:
        raise HTTPException(status_code=400, detail="Select or map at least one column.")

    job = _job_manager.create_job(
        "transfer",
        f"Copy {req.source_table} -> {tgt_conn.name}.{req.target_table}",
        detail=f"Streaming batches from {src_conn.name} (batch size {req.batch_size})...",
        task_kind="transfer",
        task_config={
            "sourceConnectionId": req.source_connection_id,
            "sourceDatabase": req.source_database,
            "tables": [req.source_table],
            "targetConnectionId": req.target_connection_id,
            "targetDatabase": req.target_database,
            "strategy": req.strategy,
            "batchSize": req.batch_size,
        },
    )

    async def _run_transfer() -> tuple[int, str | None]:
        try:
            inserted, ddl = await stream_transfer_table(
                source_config=src_conn,
                source_table=req.source_table,
                source_database=req.source_database,
                target_config=tgt_conn,
                target_table=req.target_table,
                target_database=req.target_database,
                strategy=req.strategy,
                auto_id_pk=req.auto_id_pk,
                batch_size=req.batch_size,
                clone_source_ddl=req.clone_source_ddl,
                disable_foreign_keys=req.disable_foreign_keys,
                disable_unique_checks=req.disable_unique_checks,
                insert_ignore=req.insert_ignore,
                new_columns=req.new_columns,
                mappings=req.mappings,
                on_progress=lambda p, total, msg: _job_manager.update_job(
                    job.id, processed_rows=p, total_rows=total, detail=msg
                ),
                is_cancelled=lambda: _job_manager.is_cancelled(job.id),
            )
            _job_manager.complete_job(job.id, detail=f"Transferred {inserted:,} rows", processed_rows=inserted)
            return inserted, ddl
        except Exception as exc:
            _job_manager.fail_job(job.id, str(exc))
            raise

    if req.mode == "background":
        async def _bg() -> None:
            try:
                await _run_transfer()
            except Exception:
                pass

        asyncio.create_task(_bg())
        return TransferResult(
            job_id=job.id,
            table_name=req.target_table,
            strategy=req.strategy,
            inserted_rows=0,
            ddl=None,
        )

    inserted, ddl = await _run_transfer()
    return TransferResult(
        job_id=job.id,
        table_name=req.target_table,
        strategy=req.strategy,
        inserted_rows=inserted,
        ddl=ddl,
    )


