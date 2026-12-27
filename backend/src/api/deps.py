from __future__ import annotations

from fastapi import HTTPException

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
from core.version import get_default_data_dir
from models import ConnectionConfig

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


def _require_conn(connection_id: str) -> ConnectionConfig:
    conn = _conn_store.get_connection_with_secret(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    return conn
