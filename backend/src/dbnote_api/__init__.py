from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from dbnote_core import (
    ConnectionStore,
    DriverManager,
    JobManager,
    NotebookStore,
    QueryService,
    QueryStore,
    SqlFileStore,
    TransactionManager,
)
from dbnote_drivers import (
    MAX_CONCURRENT_PER_CONNECTION,
    DriverNotInstalledError,
    cancel_queries_for_connection,
    list_active_leases,
    test_connection,
    with_driver,
)
from dbnote_formats.excel_import import (
    infer_column_type,
    preview_excel,
    read_excel_rows_for_import,
    sanitize_sql_identifier,
)
from dbnote_types import (
    ActiveConnectionsSnapshot,
    ActiveSessionEntry,
    AttachedFolder,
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
    ExcelColumnSuggestion,
    ExcelImportRequest,
    ExcelImportResult,
    ExcelPreviewRequest,
    ExcelPreviewResponse,
    InferColumnsRequest,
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
    SnapshotSummary,
    SqlDiagnostic,
    SqlFileNode,
    SqlTextRequest,
    TableColumnInfo,
    TableMutationRequest,
    TableMutationResult,
    TableRowsPage,
    TableTransferRequest,
    TransactionStatus,
    TransferResult,
)

DATA_DIR = Path(os.environ.get("DBNOTE_DATA_DIR", ".dbnote-data"))
_conn_store = ConnectionStore(DATA_DIR)
_notebook_store = NotebookStore(DATA_DIR)
_driver_manager = DriverManager(DATA_DIR)
_sql_file_store = SqlFileStore(DATA_DIR)
_query_store = QueryStore(DATA_DIR)
_tx_manager = TransactionManager()
_query_service = QueryService(_conn_store, _tx_manager)
_job_manager = JobManager()

app = FastAPI(title="DBNotebook API", version="0.1.0")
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
        detail=f"Reading rows from {src_conn.name}...",
    )
    eff_src = src_conn.model_copy(update={"database": req.source_database}) if req.source_database else src_conn
    eff_tgt = tgt_conn.model_copy(update={"database": req.target_database}) if req.target_database else tgt_conn

    try:
        _cols, all_rows = await with_driver(
            eff_src,
            lambda drv: drv.fetch_all_rows_for_transfer(req.source_table, req.source_database),
            operation="transfer_read",
        )
        projected = [[r[idx] if idx < len(r) else None for idx in indices] for r in all_rows]
        _job_manager.update_job(job.id, total_rows=len(projected), detail=f"Transferring {len(projected):,} rows...")

        inserted, ddl = await with_driver(
            eff_tgt,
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
            operation="transfer_write",
        )
        _job_manager.complete_job(job.id, detail=f"Transferred {inserted:,} rows", processed_rows=inserted)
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


@app.get("/api/jobs", response_model=list[BackgroundJob])
def list_background_jobs() -> list[BackgroundJob]:
    return _job_manager.list_jobs()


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
