from __future__ import annotations


from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from api.deps import (
    DATA_DIR,
    _conn_store,
    _driver_manager,
    _tx_manager,
)
from drivers import (
    MAX_CONCURRENT_PER_CONNECTION,
    cancel_queries_for_connection,
    list_active_leases,
    test_connection,
)
from models import (
    ActiveConnectionsSnapshot,
    ActiveSessionEntry,
    ConnectionConfig,
    ConnectionGroup,
    ConnectionPoolSummary,
    ConnectionTestResult,
    DriverKind,
    DriverManifest,
    DriverStatus,
)

router = APIRouter()


class ManifestRefreshRequest(BaseModel):
    manifest_url: str


@router.get("/api/drivers", response_model=list[DriverStatus])
def list_drivers() -> list[DriverStatus]:
    return _driver_manager.list_statuses()


@router.get("/api/drivers/manifest", response_model=DriverManifest)
def get_driver_manifest() -> DriverManifest:
    return _driver_manager.load_manifest()


@router.post("/api/drivers/manifest/refresh", response_model=DriverManifest)
async def refresh_driver_manifest(req: ManifestRefreshRequest) -> DriverManifest:
    try:
        return await _driver_manager.refresh_manifest(req.manifest_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to refresh driver manifest: {exc}") from exc


@router.post("/api/drivers/{driver_id}/install", response_model=DriverStatus)
async def install_driver(driver_id: DriverKind) -> DriverStatus:
    try:
        return await _driver_manager.install_driver(driver_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/connections")
def list_connections() -> dict:
    groups, connections = _conn_store.list_all()
    return {
        "groups": [g.model_dump(by_alias=True) for g in groups],
        "connections": [_conn_store._dump_connection(c) for c in connections],
    }


@router.get("/api/connections/active", response_model=ActiveConnectionsSnapshot)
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


@router.post("/api/connections/{connection_id}/disconnect")
async def disconnect_connection_sessions(connection_id: str) -> dict[str, int | bool]:
    cancelled_queries = cancel_queries_for_connection(connection_id)
    tx_closed = False
    if _tx_manager.status(connection_id).in_transaction:
        await _tx_manager.rollback(connection_id)
        tx_closed = True
    return {"cancelledQueries": cancelled_queries, "closedTransaction": tx_closed}


@router.post("/api/groups", response_model=ConnectionGroup)
def save_group(group: ConnectionGroup) -> ConnectionGroup:
    return _conn_store.save_group(group)


@router.delete("/api/groups/{group_id}")
def delete_group(group_id: str) -> dict[str, bool]:
    _conn_store.delete_group(group_id)
    return {"ok": True}


@router.post("/api/connections", response_model=ConnectionConfig)
def save_connection(conn: ConnectionConfig) -> ConnectionConfig:
    return _conn_store.save_connection(conn)


@router.post("/api/connections/test", response_model=ConnectionTestResult)
async def test_connection_endpoint(conn: ConnectionConfig) -> ConnectionTestResult:
    hydrated = _conn_store.hydrate_secrets(conn)
    return await test_connection(hydrated)


@router.delete("/api/connections/{connection_id}")
async def delete_connection(connection_id: str) -> dict[str, bool]:
    cancel_queries_for_connection(connection_id)
    if _tx_manager.status(connection_id).in_transaction:
        await _tx_manager.rollback(connection_id)
    _conn_store.delete_connection(connection_id)
    (DATA_DIR / "schema_cache" / f"{connection_id}.json").unlink(missing_ok=True)
    return {"ok": True}


