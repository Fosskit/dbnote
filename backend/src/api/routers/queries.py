from __future__ import annotations


from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api.deps import (
    _job_manager,
    _query_service,
    _query_store,
    _sql_file_store,
)
from drivers import (
    DriverNotInstalledError,
)
from models import (
    AttachedFolder,
    CancelQueryRequest,
    ContentSearchMatch,
    QueryRequest,
    QueryResult,
    SavedQuery,
    SqlDiagnostic,
    SqlFileNode,
    SqlTextRequest,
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


