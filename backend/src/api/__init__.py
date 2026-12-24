from __future__ import annotations

import asyncio
import datetime as dt
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import (
    ConnectionStore,
    DriverManager,
    JobManager,
    NotebookStore,
    QueryService,
    QueryStore,
    SqlFileStore,
    TaskStore,
    TransactionManager,
    WorkspaceStore,
)
from core.updater import apply_downloaded_update, check_for_update, download_update_installer, get_system_info
from core.version import APP_NAME, APP_VERSION, get_default_data_dir
from core.tool_runners import (
    execute_saved_task,
    execute_task_list,
    run_backup_tool,
    run_dump_tool,
    run_export_tool,
    run_multi_transfer,
)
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
from sql import format_sql, validate_sql_syntax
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

DATA_DIR = get_default_data_dir()
_conn_store = ConnectionStore(DATA_DIR)
_notebook_store = NotebookStore(DATA_DIR)
_driver_manager = DriverManager(DATA_DIR)
_sql_file_store = SqlFileStore(DATA_DIR)
_query_store = QueryStore(DATA_DIR)
_task_store = TaskStore(DATA_DIR)
_workspace_store = WorkspaceStore(DATA_DIR)
_tx_manager = TransactionManager()
_query_service = QueryService(_conn_store, _tx_manager)
_job_manager = JobManager(data_dir=DATA_DIR)

app = FastAPI(title=f"{APP_NAME} API", version=APP_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


class ManifestRefreshRequest(BaseModel):
    manifest_url: str


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/drivers", response_model=list[DriverStatus])
def list_drivers() -> list[DriverStatus]:
    return _driver_manager.list_statuses()


@app.get("/api/drivers/manifest", response_model=DriverManifest)
def get_driver_manifest() -> DriverManifest:
    return _driver_manager.load_manifest()


@app.post("/api/drivers/manifest/refresh", response_model=DriverManifest)
async def refresh_driver_manifest(req: ManifestRefreshRequest) -> DriverManifest:
    try:
        return await _driver_manager.refresh_manifest(req.manifest_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to refresh driver manifest: {exc}") from exc


@app.post("/api/drivers/{driver_id}/install", response_model=DriverStatus)
async def install_driver(driver_id: DriverKind) -> DriverStatus:
    try:
        return await _driver_manager.install_driver(driver_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/connections")
def list_connections() -> dict:
    groups, connections = _conn_store.list_all()
    return {
        "groups": [g.model_dump(by_alias=True) for g in groups],
        "connections": [_conn_store._dump_connection(c) for c in connections],
    }


@app.get("/api/connections/active", response_model=ActiveConnectionsSnapshot)
def get_active_connections() -> ActiveConnectionsSnapshot:
    _, connections = _conn_store.list_all()
    leases = list_active_leases()
    tx_sessions = _tx_manager.list_sessions()
    all_sessions = [ActiveSessionEntry.model_validate(s) for s in (leases + tx_sessions)]
    tx_conn_ids = {s["connection_id"] for s in tx_sessions}

    counts_by_conn: dict[str, int] = {}
    for s in all_sessions:
        counts_by_conn[s.connection_id] = counts_by_conn.get(s.connection_id, 0) + 1

    summaries: list[ConnectionPoolSummary] = []
    for conn in connections:
        active_cnt = counts_by_conn.get(conn.id, 0)
        in_tx = conn.id in tx_conn_ids
        if active_cnt > 0 or in_tx:
            summaries.append(
                ConnectionPoolSummary(
                    connection_id=conn.id,
                    connection_name=conn.name,
                    driver=conn.driver,
                    active_count=active_cnt,
                    max_concurrent=MAX_CONCURRENT_PER_CONNECTION,
                    in_transaction=in_tx,
                )
            )

    return ActiveConnectionsSnapshot(
        max_concurrent_per_connection=MAX_CONCURRENT_PER_CONNECTION,
        sessions=all_sessions,
        connections=summaries,
    )


@app.post("/api/connections/{connection_id}/disconnect")
async def disconnect_connection_sessions(connection_id: str) -> dict[str, int | bool]:
    cancelled_queries = cancel_queries_for_connection(connection_id)
    tx_closed = False
    if _tx_manager.status(connection_id).in_transaction:
        await _tx_manager.rollback(connection_id)
        tx_closed = True
    return {"cancelledQueries": cancelled_queries, "closedTransaction": tx_closed}


@app.post("/api/groups", response_model=ConnectionGroup)
def save_group(group: ConnectionGroup) -> ConnectionGroup:
    return _conn_store.save_group(group)


@app.delete("/api/groups/{group_id}")
def delete_group(group_id: str) -> dict[str, bool]:
    _conn_store.delete_group(group_id)
    return {"ok": True}


@app.post("/api/connections", response_model=ConnectionConfig)
def save_connection(conn: ConnectionConfig) -> ConnectionConfig:
    return _conn_store.save_connection(conn)


@app.post("/api/connections/test", response_model=ConnectionTestResult)
async def test_connection_endpoint(conn: ConnectionConfig) -> ConnectionTestResult:
    hydrated = _conn_store.hydrate_secrets(conn)
    return await test_connection(hydrated)


@app.delete("/api/connections/{connection_id}")
def delete_connection(connection_id: str) -> dict[str, bool]:
    _conn_store.delete_connection(connection_id)
    return {"ok": True}


@app.get("/api/connections/{connection_id}/databases")
async def list_databases(connection_id: str) -> list[str]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(conn, lambda drv: drv.list_databases())
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@app.get("/api/connections/{connection_id}/tables")
async def list_tables(connection_id: str, database: str | None = Query(None)) -> list[str]:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await with_driver(conn, lambda drv: drv.list_tables(database))
    except DriverNotInstalledError as exc:
        raise HTTPException(status_code=424, detail=str(exc)) from exc


@app.get("/api/connections/{connection_id}/tables/{table_name}/columns", response_model=list[TableColumnInfo])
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


@app.get("/api/connections/{connection_id}/tables/{table_name}/details", response_model=TableDetails)
async def get_table_details_endpoint(
    connection_id: str,
    table_name: str,
    database: str | None = Query(None),
) -> TableDetails:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    return await with_driver(conn, lambda drv: drv.get_table_details(table_name, database), operation="details")


@app.post("/api/connections/{connection_id}/tables/{table_name}/alter")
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
    sql = await with_driver(conn, lambda drv: drv.alter_table(table_name, req), operation="alter")
    return {"ok": True, "sql": sql}


@app.get("/api/connections/{connection_id}/tables/{table_name}/ddl")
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


@app.get("/api/connections/{connection_id}/tables/{table_name}/rows", response_model=TableRowsPage)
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


@app.post("/api/connections/{connection_id}/tables/{table_name}/mutate", response_model=TableMutationResult)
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


@app.get("/api/transactions/{connection_id}", response_model=TransactionStatus)
def get_transaction_status(connection_id: str) -> TransactionStatus:
    return _tx_manager.status(connection_id)


@app.post("/api/transactions/{connection_id}/begin", response_model=TransactionStatus)
async def begin_transaction(connection_id: str) -> TransactionStatus:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        return await _tx_manager.begin(conn)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/transactions/{connection_id}/commit", response_model=TransactionStatus)
async def commit_transaction(connection_id: str) -> TransactionStatus:
    return await _tx_manager.commit(connection_id)


@app.post("/api/transactions/{connection_id}/rollback", response_model=TransactionStatus)
async def rollback_transaction(connection_id: str) -> TransactionStatus:
    return await _tx_manager.rollback(connection_id)


class SqlFileWriteRequest(BaseModel):
    path: str
    content: str = ""


class AttachFolderRequest(BaseModel):
    path: str
    name: str | None = None


@app.get("/api/sql-files", response_model=list[SqlFileNode])
def list_sql_files() -> list[SqlFileNode]:
    return _sql_file_store.list_tree()


@app.post("/api/sql-files/attach", response_model=AttachedFolder)
def attach_sql_folder(req: AttachFolderRequest) -> AttachedFolder:
    try:
        return _sql_file_store.attach_folder(req.path, req.name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/sql-files/attach")
def detach_sql_folder(root_id: str = Query(...)) -> dict[str, bool]:
    _sql_file_store.detach_folder(root_id)
    return {"ok": True}


@app.get("/api/sql-files/content")
def read_sql_file(path: str = Query(...)) -> dict[str, str]:
    try:
        return {"path": path, "content": _sql_file_store.read_file(path)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/sql-files/save")
def save_sql_file(req: SqlFileWriteRequest) -> dict[str, str]:
    return {"path": _sql_file_store.save_file(req.path, req.content)}


@app.post("/api/sql-files/folder")
def create_sql_folder(req: SqlFileWriteRequest) -> dict[str, str]:
    return {"path": _sql_file_store.create_folder(req.path)}


@app.delete("/api/sql-files")
def delete_sql_file(path: str = Query(...)) -> dict[str, bool]:
    _sql_file_store.delete_path(path)
    return {"ok": True}


@app.get("/api/queries", response_model=list[SavedQuery])
def list_queries() -> list[SavedQuery]:
    return _query_store.list_all()


@app.get("/api/search/content", response_model=list[ContentSearchMatch])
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


@app.post("/api/queries", response_model=SavedQuery)
def save_query(query: SavedQuery) -> SavedQuery:
    return _query_store.save(query)


@app.delete("/api/queries/{query_id}")
def delete_query(query_id: str) -> dict[str, bool]:
    _query_store.delete(query_id)
    return {"ok": True}


@app.post("/api/sql/lint", response_model=list[SqlDiagnostic])
def lint_sql(req: SqlTextRequest) -> list[SqlDiagnostic]:
    return validate_sql_syntax(req.sql, req.driver)


@app.post("/api/sql/format")
def format_sql_endpoint(req: SqlTextRequest) -> dict[str, str]:
    try:
        return {"formatted": format_sql(req.sql, req.driver)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_SYSTEM_DBS = {"information_schema", "performance_schema", "mysql", "sys", "system"}


@app.get("/api/connections/{connection_id}/schema-cache", response_model=ConnectionSchemaCache)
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


@app.post("/api/query", response_model=QueryResult)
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


@app.post("/api/query/cancel")
def cancel_query(req: CancelQueryRequest) -> dict[str, bool]:
    return {"cancelled": _query_service.cancel(req.query_id)}


@app.post("/api/import/excel/preview", response_model=ExcelPreviewResponse)
def preview_excel_import(req: ExcelPreviewRequest) -> ExcelPreviewResponse:
    return preview_excel(
        content_base64=req.content_base64,
        sheet_name=req.sheet_name,
        has_header=req.has_header,
        driver=req.driver,
    )


@app.post("/api/import/excel/execute", response_model=ExcelImportResult)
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


@app.post("/api/transfer/infer-columns", response_model=list[ExcelColumnSuggestion])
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


@app.post("/api/transfer/rows", response_model=TransferResult)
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


@app.post("/api/transfer/table", response_model=TransferResult)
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


@app.get("/api/jobs", response_model=list[BackgroundJob])
def list_background_jobs() -> list[BackgroundJob]:
    return _job_manager.list_jobs()


@app.get("/api/workspace", response_model=WorkspaceState)
def get_workspace() -> WorkspaceState:
    return _workspace_store.load()


@app.put("/api/workspace", response_model=WorkspaceState)
def save_workspace(patch: dict[str, Any]) -> WorkspaceState:
    return _workspace_store.update(patch)


class DownloadUpdateRequest(BaseModel):
    downloadUrl: str
    assetName: str
    sha256: str | None = None


class ApplyUpdateRequest(BaseModel):
    installerPath: str


@app.get("/api/system/version")
def system_version() -> dict[str, Any]:
    return get_system_info()


@app.get("/api/system/check-update")
async def system_check_update(channel: str = Query("beta")) -> dict[str, Any]:
    ch = "stable" if channel == "stable" else "beta"
    return await check_for_update(channel=ch)  # type: ignore[arg-type]


@app.post("/api/system/download-update")
async def system_download_update(req: DownloadUpdateRequest) -> dict[str, str]:
    path = await download_update_installer(req.downloadUrl, req.assetName, req.sha256, _job_manager)
    return {"installerPath": str(path)}


@app.post("/api/system/apply-update")
def system_apply_update(req: ApplyUpdateRequest) -> dict[str, Any]:
    return apply_downloaded_update(Path(req.installerPath))


@app.post("/api/jobs/{job_id}/cancel")
def cancel_background_job(job_id: str) -> dict[str, bool]:
    job = _job_manager.request_cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.query_id:
        _query_service.cancel(job.query_id)
    return {"ok": True}


@app.delete("/api/jobs/finished")
def clear_finished_jobs() -> dict[str, int]:
    return {"removed": _job_manager.clear_finished()}


@app.get("/api/notebook/library", response_model=NotebookLibrary)
def load_notebook_library() -> NotebookLibrary:
    return _notebook_store.load_library()


@app.post("/api/notebook/notebooks", response_model=NotebookMeta)
def save_notebook(notebook: NotebookMeta) -> NotebookMeta:
    return _notebook_store.save_notebook(notebook)


@app.delete("/api/notebook/notebooks/{notebook_id}")
def delete_notebook(notebook_id: str) -> dict[str, bool]:
    _notebook_store.delete_notebook(notebook_id)
    return {"ok": True}


@app.get("/api/notebook/pages/{page_id}", response_model=NotebookPage | None)
def load_notebook_page(page_id: str) -> NotebookPage | None:
    return _notebook_store.load_page(page_id)


@app.post("/api/notebook/pages", response_model=NotebookPage)
def save_notebook_page(page: NotebookPage) -> NotebookPage:
    return _notebook_store.save_page(page)


@app.delete("/api/notebook/pages/{page_id}")
def delete_notebook_page(page_id: str) -> dict[str, bool]:
    _notebook_store.delete_page(page_id)
    return {"ok": True}


@app.get("/api/notebook/snapshots", response_model=list[SnapshotSummary])
def list_notebook_snapshots() -> list[SnapshotSummary]:
    return _notebook_store.list_snapshots()


@app.post("/api/notebook/snapshots", response_model=NotebookSnapshotMeta)
def save_notebook_snapshot(snapshot: NotebookSnapshot) -> NotebookSnapshotMeta:
    return _notebook_store.save_snapshot(snapshot)


@app.get("/api/notebook/snapshots/{snapshot_id}", response_model=NotebookSnapshot | None)
def load_notebook_snapshot_raw(snapshot_id: str) -> NotebookSnapshot | None:
    return _notebook_store.load_snapshot_raw(snapshot_id)


@app.get("/api/notebook/snapshots/{snapshot_id}/page", response_model=NotebookSnapshotPage | None)
def load_notebook_snapshot_page(
    snapshot_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
) -> NotebookSnapshotPage | None:
    return _notebook_store.load_snapshot_page(snapshot_id, offset=offset, limit=limit)


@app.delete("/api/notebook/snapshots/{snapshot_id}")
def delete_notebook_snapshot(snapshot_id: str) -> dict[str, bool]:
    _notebook_store.delete_snapshot(snapshot_id)
    return {"ok": True}


# --- Tools, Saved Tasks & Task Lists ---


def _require_conn(connection_id: str) -> ConnectionConfig:
    conn = _conn_store.get_connection(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail=f"Connection '{connection_id}' not found")
    return conn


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


@app.post("/api/tools/transfer", response_model=ToolRunResult)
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


@app.post("/api/tools/export", response_model=ToolRunResult)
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


@app.post("/api/tools/backup", response_model=ToolRunResult)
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


@app.post("/api/tools/dump", response_model=ToolRunResult)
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


@app.get("/api/tasks", response_model=list[SavedTask])
def list_saved_tasks() -> list[SavedTask]:
    return _task_store.list_tasks()


@app.post("/api/tasks", response_model=SavedTask)
def create_saved_task(req: SavedTaskCreate) -> SavedTask:
    return _task_store.create_task(req)


@app.put("/api/tasks/{task_id}", response_model=SavedTask)
def update_saved_task(task_id: str, req: SavedTaskUpdate) -> SavedTask:
    updated = _task_store.update_task(task_id, req)
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found")
    return updated


@app.delete("/api/tasks/{task_id}")
def delete_saved_task(task_id: str) -> dict[str, bool]:
    if not _task_store.delete_task(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True}


@app.post("/api/tasks/{task_id}/run", response_model=ToolRunResult)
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


@app.get("/api/task-lists", response_model=list[TaskList])
def list_task_lists() -> list[TaskList]:
    return _task_store.list_task_lists()


@app.post("/api/task-lists", response_model=TaskList)
def create_task_list(req: TaskListCreate) -> TaskList:
    return _task_store.create_task_list(req)


@app.put("/api/task-lists/{list_id}", response_model=TaskList)
def update_task_list(list_id: str, req: TaskListUpdate) -> TaskList:
    updated = _task_store.update_task_list(list_id, req)
    if not updated:
        raise HTTPException(status_code=404, detail="Task list not found")
    return updated


@app.delete("/api/task-lists/{list_id}")
def delete_task_list(list_id: str) -> dict[str, bool]:
    if not _task_store.delete_task_list(list_id):
        raise HTTPException(status_code=404, detail="Task list not found")
    return {"ok": True}


@app.post("/api/task-lists/{list_id}/run", response_model=ToolRunResult)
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


async def _auto_execute_loop() -> None:
    # Run startup-enabled tasks/task-lists once after a short delay
    await asyncio.sleep(3)
    for task in _task_store.list_tasks():
        if task.auto_execute.enabled and task.auto_execute.schedule_type == "startup":
            try:
                await execute_saved_task(task, _require_conn, _job_manager, _task_store, allow_destructive=False)
            except Exception:
                pass
    for tl in _task_store.list_task_lists():
        if tl.auto_execute.enabled and tl.auto_execute.schedule_type == "startup":
            try:
                await execute_task_list(tl, _require_conn, _job_manager, _task_store, allow_destructive=False)
            except Exception:
                pass

    # Periodic schedule check (every 20s so minute-precision cron/calendar schedules never miss)
    while True:
        await asyncio.sleep(20)
        now_utc = dt.datetime.now(dt.timezone.utc)
        now_local = dt.datetime.now().astimezone()
        for task in _task_store.list_tasks():
            if _is_schedule_due(task.auto_execute, task.last_run_at, now_local, now_utc):
                try:
                    await execute_saved_task(task, _require_conn, _job_manager, _task_store, allow_destructive=False)
                except Exception:
                    pass
        for tl in _task_store.list_task_lists():
            if _is_schedule_due(tl.auto_execute, tl.last_run_at, now_local, now_utc):
                try:
                    await execute_task_list(tl, _require_conn, _job_manager, _task_store, allow_destructive=False)
                except Exception:
                    pass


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

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = resolved / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_file)


mount_frontend_dist()
