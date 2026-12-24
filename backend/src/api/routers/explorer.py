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


@router.get("/api/connections/{connection_id}/databases")
async def list_databases(connection_id: str) -> list[str]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(conn, lambda drv: drv.list_databases())
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@router.get("/api/connections/{connection_id}/tables")
async def list_tables(connection_id: str, database: str | None = Query(None)) -> list[str]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(conn, lambda drv: drv.list_tables(database))
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@router.get("/api/connections/{connection_id}/tables/{table_name}/columns", response_model=list[TableColumnInfo])
async def list_table_columns(
    connection_id: str,
    table_name: str,
    database: str | None = Query(None),
) -> list[TableColumnInfo]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(conn, lambda drv: drv.list_columns(table_name, database))
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/connections/{connection_id}/tables/{table_name}/details", response_model=TableDetails)
async def get_table_details_endpoint(
    connection_id: str,
    table_name: str,
    database: str | None = Query(None),
) -> TableDetails:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    return await with_driver(conn, lambda drv: drv.get_table_details(table_name, database), operation="details")


@router.post("/api/connections/{connection_id}/tables/{table_name}/alter")
async def alter_table_endpoint(
    connection_id: str,
    table_name: str,
    req: TableAlterRequest,
) -> dict[str, Any]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    if conn.read_only:
        raise HTTPException(status_code=403, detail="Connection is read-only; altering tables is blocked.")
    if conn.environment == "prod" and not req.allow_destructive:
        raise HTTPException(
            status_code=403,
            detail="Altering tables on a Production connection requires explicit confirmation.",
        )
    sql = await with_driver(conn, lambda drv: drv.alter_table(table_name, req), operation="alter")
    return {"ok": True, "sql": sql}


@router.get("/api/connections/{connection_id}/tables/{table_name}/ddl")
async def get_table_ddl(
    connection_id: str,
    table_name: str,
    database: str | None = Query(None),
) -> dict[str, str]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        ddl = await with_driver(conn, lambda drv: drv.get_ddl(table_name, database))
        return {"ddl": ddl}
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@router.get("/api/connections/{connection_id}/tables/{table_name}/rows", response_model=TableRowsPage)
async def fetch_table_rows(
    connection_id: str,
    table_name: str,
    database: str | None = Query(None),
    where_clause: str | None = Query(None),
    order_by: str | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> TableRowsPage:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(
            conn,
            lambda drv: drv.fetch_rows(
                table_name,
                offset=offset,
                limit=limit,
                database=database,
                where_clause=where_clause,
                order_by=order_by,
            ),
        )
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@router.post("/api/connections/{connection_id}/tables/{table_name}/mutate", response_model=TableMutationResult)
async def mutate_table(
    connection_id: str,
    table_name: str,
    req: TableMutationRequest,
) -> TableMutationResult:
    try:
        return await _query_service.mutate_table(connection_id, table_name, req)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/transactions/{connection_id}", response_model=TransactionStatus)
def get_transaction_status(connection_id: str) -> TransactionStatus:
    return _tx_manager.status(connection_id)


@router.post("/api/transactions/{connection_id}/begin", response_model=TransactionStatus)
async def begin_transaction(connection_id: str) -> TransactionStatus:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await _tx_manager.begin(conn)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/transactions/{connection_id}/commit", response_model=TransactionStatus)
async def commit_transaction(connection_id: str) -> TransactionStatus:
    return await _tx_manager.commit(connection_id)


@router.post("/api/transactions/{connection_id}/rollback", response_model=TransactionStatus)
async def rollback_transaction(connection_id: str) -> TransactionStatus:
    return await _tx_manager.rollback(connection_id)



_SYSTEM_DBS = {"information_schema", "mysql", "performance_schema", "sys", "system"}


@router.get("/api/connections/{connection_id}/schema-cache", response_model=ConnectionSchemaCache)
async def get_connection_schema_cache(
    connection_id: str,
    database: str | None = Query(None),
    refresh: bool = Query(False),
) -> ConnectionSchemaCache:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    if conn.driver == "redis":
        return ConnectionSchemaCache(connection_id=connection_id)

    cache_file = DATA_DIR / "schema_cache" / f"{connection_id}.json"
    if not refresh and not database and cache_file.is_file():
        try:
            return ConnectionSchemaCache.model_validate_json(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    try:
        async def _collect(drv):
            dbs = await drv.list_databases()
            visible = set(conn.visible_databases) if conn.visible_databases else None
            candidate_dbs = [
                d for d in dbs
                if (visible is None or d in visible) and d.lower() not in _SYSTEM_DBS
            ]
            if not candidate_dbs:
                candidate_dbs = dbs[:5]

            tables_by_db: dict[str, list[str]] = {}
            columns_by_table: dict[str, list[TableColumnInfo]] = {}

            # Fetch tables across visible/user databases (cap at 15 DBs for speed).
            for db_name in candidate_dbs[:15]:
                try:
                    tables = await drv.list_tables(db_name)
                    tables_by_db[db_name] = tables
                except Exception:
                    continue

            # Fetch columns for active database (or first user database, up to 60 tables).
            target_db = database or conn.database or (candidate_dbs[0] if candidate_dbs else None)
            if target_db:
                if target_db not in tables_by_db:
                    try:
                        tables_by_db[target_db] = await drv.list_tables(target_db)
                    except Exception:
                        tables_by_db[target_db] = []
                for tbl in tables_by_db.get(target_db, [])[:60]:
                    try:
                        cols = await drv.list_columns(tbl, target_db)
                        columns_by_table[f"{target_db}.{tbl}"] = cols
                        columns_by_table[tbl] = cols
                    except Exception:
                        pass

            result = ConnectionSchemaCache(
                connection_id=connection_id,
                databases=dbs,
                tables_by_database=tables_by_db,
                columns_by_table=columns_by_table,
            )
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            return result

        return await with_driver(conn, _collect)
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


