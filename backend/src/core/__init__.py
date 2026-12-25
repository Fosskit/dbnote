from __future__ import annotations

import json
import re
from pathlib import Path

from core.driver_manager import DriverManager
from core.queries import QueryStore
from core.secrets import SecretVault
from core.jobs import JobManager
from core.sql_files import SqlFileStore
from core.tasks import TaskStore
from core.transactions import TransactionManager
from core.workspace import WorkspaceStore
from drivers import cancel_active_query, with_driver
from sql import classify_sql_risk
from models import (
    ConnectionConfig,
    ConnectionGroup,
    NotebookLibrary,
    NotebookMeta,
    NotebookPage,
    NotebookPageMeta,
    NotebookSnapshot,
    NotebookSnapshotMeta,
    NotebookSnapshotPage,
    QueryRequest,
    QueryResult,
    SnapshotSummary,
    TableMutationRequest,
    TableMutationResult,
)

__all__ = [
    "ConnectionStore",
    "DriverManager",
    "JobManager",
    "NotebookStore",
    "QueryService",
    "QueryStore",
    "SecretVault",
    "SqlFileStore",
    "TaskStore",
    "TransactionManager",
    "WorkspaceStore",
]

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _validate_id(value: str) -> str:
    if not _SAFE_ID_RE.match(value):
        raise ValueError(f"Invalid identifier: {value}")
    return value


def _write_json_atomic(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


class ConnectionStore:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "connections.json"
        self._vault = SecretVault(data_dir)

    def _load_raw(self) -> dict:
        if not self._path.exists():
            return {"groups": [], "connections": []}
        return json.loads(self._path.read_text(encoding="utf-8"))

    def _sanitize_connection(self, conn: ConnectionConfig) -> ConnectionConfig:
        ssh_clean = None
        if conn.ssh is not None:
            ssh_clean = conn.ssh.model_copy(
                update={
                    "password": None,
                    "passphrase": None,
                    "has_password": self._vault.has_secret(conn.id, "ssh_password"),
                    "has_passphrase": self._vault.has_secret(conn.id, "ssh_passphrase"),
                }
            )
        return conn.model_copy(
            update={
                "password": None,
                "has_password": self._vault.has_password(conn.id),
                "ssh": ssh_clean,
            }
        )

    def _dump_connection(self, conn: ConnectionConfig) -> dict:
        data = conn.model_dump(by_alias=True, exclude={"password"})
        if isinstance(data.get("ssh"), dict):
            data["ssh"].pop("password", None)
            data["ssh"].pop("passphrase", None)
        return data

    def list_all(self) -> tuple[list[ConnectionGroup], list[ConnectionConfig]]:
        raw = self._load_raw()
        groups = [ConnectionGroup.model_validate(g) for g in raw.get("groups", [])]
        conns = [self._sanitize_connection(ConnectionConfig.model_validate(item)) for item in raw.get("connections", [])]
        return groups, conns

    def save_group(self, group: ConnectionGroup) -> ConnectionGroup:
        _validate_id(group.id)
        groups, conns = self.list_all()
        groups = [g for g in groups if g.id != group.id] + [group]
        groups.sort(key=lambda g: g.order_index)
        _write_json_atomic(
            self._path,
            {
                "groups": [g.model_dump(by_alias=True) for g in groups],
                "connections": [self._dump_connection(c) for c in conns],
            },
        )
        return group

    def save_connection(self, conn: ConnectionConfig) -> ConnectionConfig:
        _validate_id(conn.id)
        if conn.password is not None:
            self._vault.set_password(conn.id, conn.password)
        if conn.ssh is not None:
            if conn.ssh.password is not None:
                self._vault.set_secret(conn.id, "ssh_password", conn.ssh.password)
            if conn.ssh.passphrase is not None:
                self._vault.set_secret(conn.id, "ssh_passphrase", conn.ssh.passphrase)

        sanitized = self._sanitize_connection(conn)
        groups, conns = self.list_all()
        conns = [c for c in conns if c.id != sanitized.id] + [sanitized]
        _write_json_atomic(
            self._path,
            {
                "groups": [g.model_dump(by_alias=True) for g in groups],
                "connections": [self._dump_connection(c) for c in conns],
            },
        )
        return sanitized

    def get_connection(self, connection_id: str) -> ConnectionConfig | None:
        _, conns = self.list_all()
        return next((c for c in conns if c.id == connection_id), None)

    def hydrate_secrets(self, conn: ConnectionConfig) -> ConnectionConfig:
        ssh_hydrated = conn.ssh
        if ssh_hydrated is not None:
            ssh_hydrated = ssh_hydrated.model_copy(
                update={
                    "password": ssh_hydrated.password or self._vault.get_secret(conn.id, "ssh_password"),
                    "passphrase": ssh_hydrated.passphrase or self._vault.get_secret(conn.id, "ssh_passphrase"),
                }
            )
        return conn.model_copy(
            update={
                "password": conn.password or self._vault.get_password(conn.id),
                "ssh": ssh_hydrated,
            }
        )

    def get_connection_with_secret(self, connection_id: str) -> ConnectionConfig | None:
        conn = self.get_connection(connection_id)
        if not conn:
            return None
        return self.hydrate_secrets(conn)

    def delete_group(self, group_id: str) -> None:
        _validate_id(group_id)
        groups, conns = self.list_all()
        groups = [g for g in groups if g.id != group_id]
        updated_conns = [
            c.model_copy(update={"group_id": None}) if c.group_id == group_id else c
            for c in conns
        ]
        _write_json_atomic(
            self._path,
            {
                "groups": [g.model_dump(by_alias=True) for g in groups],
                "connections": [self._dump_connection(c) for c in updated_conns],
            },
        )

    def delete_connection(self, connection_id: str) -> None:
        _validate_id(connection_id)
        self._vault.delete_secret(connection_id)
        groups, conns = self.list_all()
        conns = [c for c in conns if c.id != connection_id]
        _write_json_atomic(
            self._path,
            {
                "groups": [g.model_dump(by_alias=True) for g in groups],
                "connections": [self._dump_connection(c) for c in conns],
            },
        )


class NotebookStore:
    def __init__(self, data_dir: Path) -> None:
        self._root = data_dir / "notebook"
        self._pages_dir = self._root / "pages"
        self._snapshots_dir = self._root / "snapshots"
        self._snapshots_index_path = self._snapshots_dir / "_index.json"
        self._library_path = self._root / "library.json"

    def load_library(self) -> NotebookLibrary:
        if not self._library_path.exists():
            return NotebookLibrary()
        return NotebookLibrary.model_validate_json(self._library_path.read_text(encoding="utf-8"))

    def _save_library(self, lib: NotebookLibrary) -> None:
        _write_json_atomic(self._library_path, lib.model_dump(by_alias=True))

    def save_notebook(self, notebook: NotebookMeta) -> NotebookMeta:
        _validate_id(notebook.id)
        lib = self.load_library()
        lib.notebooks = [n for n in lib.notebooks if n.id != notebook.id] + [notebook]
        lib.notebooks.sort(key=lambda n: n.order_index)
        self._save_library(lib)
        return notebook

    def delete_notebook(self, notebook_id: str) -> None:
        _validate_id(notebook_id)
        lib = self.load_library()
        for p in [page for page in lib.pages if page.notebook_id == notebook_id]:
            self.delete_page(p.id)
        lib = self.load_library()
        lib.notebooks = [n for n in lib.notebooks if n.id != notebook_id]
        self._save_library(lib)

    def load_page(self, page_id: str) -> NotebookPage | None:
        _validate_id(page_id)
        path = self._pages_dir / f"{page_id}.json"
        if not path.exists():
            return None
        return NotebookPage.model_validate_json(path.read_text(encoding="utf-8"))

    def save_page(self, page: NotebookPage) -> NotebookPage:
        _validate_id(page.id)
        _validate_id(page.notebook_id)
        _write_json_atomic(self._pages_dir / f"{page.id}.json", page.model_dump(by_alias=True))
        lib = self.load_library()
        meta = NotebookPageMeta(
            id=page.id,
            notebook_id=page.notebook_id,
            title=page.title,
            order_index=page.order_index,
            created_at=page.created_at,
            updated_at=page.updated_at,
        )
        lib.pages = [p for p in lib.pages if p.id != page.id] + [meta]
        lib.pages.sort(key=lambda p: p.order_index)
        self._save_library(lib)
        return page

    def delete_page(self, page_id: str) -> None:
        _validate_id(page_id)
        page = self.load_page(page_id)
        if page:
            for block in page.blocks:
                if block.snapshot:
                    self.delete_snapshot(block.snapshot.id)
        path = self._pages_dir / f"{page_id}.json"
        if path.exists():
            path.unlink()
        lib = self.load_library()
        lib.pages = [p for p in lib.pages if p.id != page_id]
        self._save_library(lib)

    def _snapshot_index_entry(self, snap: NotebookSnapshot) -> dict:
        return {
            "id": snap.id,
            "blockId": snap.block_id,
            "pageId": snap.page_id,
            "createdAt": snap.created_at,
            "columns": snap.columns,
            "totalRows": snap.total_rows,
            "executionTimeMs": snap.execution_time_ms,
            "sql": snap.sql,
            "connectionId": snap.connection_id,
            "database": snap.database,
        }

    def _load_snapshot_index(self) -> dict[str, dict]:
        if self._snapshots_index_path.exists():
            try:
                raw = json.loads(self._snapshots_index_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
            except Exception:
                pass
        index: dict[str, dict] = {}
        if self._snapshots_dir.exists():
            for path in self._snapshots_dir.glob("*.json"):
                if path.name == "_index.json":
                    continue
                try:
                    snap = NotebookSnapshot.model_validate_json(path.read_text(encoding="utf-8"))
                    index[snap.id] = self._snapshot_index_entry(snap)
                except Exception:
                    continue
            if index:
                _write_json_atomic(self._snapshots_index_path, index)
        return index

    def save_snapshot(self, snapshot: NotebookSnapshot) -> NotebookSnapshotMeta:
        _validate_id(snapshot.id)
        _validate_id(snapshot.block_id)
        _validate_id(snapshot.page_id)
        snapshot.total_rows = len(snapshot.rows)
        _write_json_atomic(
            self._snapshots_dir / f"{snapshot.id}.json",
            snapshot.model_dump(by_alias=True),
        )
        index = self._load_snapshot_index()
        index[snapshot.id] = self._snapshot_index_entry(snapshot)
        _write_json_atomic(self._snapshots_index_path, index)
        return NotebookSnapshotMeta(
            id=snapshot.id,
            block_id=snapshot.block_id,
            page_id=snapshot.page_id,
            created_at=snapshot.created_at,
            columns=snapshot.columns,
            total_rows=snapshot.total_rows,
            execution_time_ms=snapshot.execution_time_ms,
        )

    def load_snapshot_raw(self, snapshot_id: str) -> NotebookSnapshot | None:
        _validate_id(snapshot_id)
        path = self._snapshots_dir / f"{snapshot_id}.json"
        if not path.exists():
            return None
        return NotebookSnapshot.model_validate_json(path.read_text(encoding="utf-8"))

    def load_snapshot_page(
        self, snapshot_id: str, offset: int = 0, limit: int = 50
    ) -> NotebookSnapshotPage | None:
        snap = self.load_snapshot_raw(snapshot_id)
        if not snap:
            return None
        total = len(snap.rows)
        start = min(max(offset, 0), total)
        safe_limit = min(max(limit, 1), 500)
        return NotebookSnapshotPage(
            id=snap.id,
            block_id=snap.block_id,
            page_id=snap.page_id,
            created_at=snap.created_at,
            columns=snap.columns,
            rows=snap.rows[start : start + safe_limit],
            total_rows=total,
            offset=start,
            limit=safe_limit,
            execution_time_ms=snap.execution_time_ms,
        )

    def delete_snapshot(self, snapshot_id: str) -> None:
        _validate_id(snapshot_id)
        path = self._snapshots_dir / f"{snapshot_id}.json"
        if path.exists():
            path.unlink()
        if self._snapshots_index_path.exists():
            index = self._load_snapshot_index()
            if snapshot_id in index:
                del index[snapshot_id]
                _write_json_atomic(self._snapshots_index_path, index)

    def list_snapshots(self) -> list[SnapshotSummary]:
        lib = self.load_library()
        nb_by_id = {n.id: n for n in lib.notebooks}
        page_meta_by_id = {p.id: p for p in lib.pages}
        block_titles: dict[str, str] = {}
        for page_meta in lib.pages:
            page = self.load_page(page_meta.id)
            if page:
                for b in page.blocks:
                    block_titles[b.id] = b.title

        summaries: list[SnapshotSummary] = []
        index = self._load_snapshot_index()
        for entry in index.values():
            try:
                page_id = str(entry.get("pageId") or "")
                block_id = str(entry.get("blockId") or "")
                page_meta = page_meta_by_id.get(page_id)
                nb = nb_by_id.get(page_meta.notebook_id) if page_meta else None
                summaries.append(
                    SnapshotSummary(
                        id=str(entry["id"]),
                        block_id=block_id,
                        page_id=page_id,
                        notebook_name=nb.name if nb else "Notebook",
                        page_title=page_meta.title if page_meta else "Page",
                        block_title=block_titles.get(block_id, "Query"),
                        created_at=str(entry.get("createdAt") or ""),
                        columns=list(entry.get("columns") or []),
                        total_rows=int(entry.get("totalRows") or 0),
                        execution_time_ms=int(entry.get("executionTimeMs") or 0),
                        sql=str(entry.get("sql") or ""),
                        connection_id=entry.get("connectionId"),
                        database=entry.get("database"),
                    )
                )
            except Exception:
                continue
        summaries.sort(key=lambda s: s.created_at, reverse=True)
        return summaries


class QueryService:
    def __init__(self, connections: ConnectionStore, tx_manager: TransactionManager | None = None) -> None:
        self._connections = connections
        self._tx_manager = tx_manager

    async def execute(self, req: QueryRequest) -> QueryResult:
        conn = self._connections.get_connection_with_secret(req.connection_id)
        if not conn:
            raise ValueError(f"Connection not found: {req.connection_id}")
        risk = classify_sql_risk(req.sql, conn.driver)
        if conn.read_only and risk != "read":
            raise PermissionError("Connection is read-only; write/destructive SQL is blocked.")
        if conn.environment == "prod" and risk == "destructive" and not req.allow_destructive:
            raise PermissionError("Destructive SQL on prod connection requires explicit confirmation.")

        if self._tx_manager and self._tx_manager.status(req.connection_id).in_transaction:
            columns, rows, elapsed_ms, message = await self._tx_manager.execute_in_tx(req.connection_id, req.sql)
        else:
            effective_conn = conn.model_copy(update={"database": req.database}) if req.database else conn
            columns, rows, elapsed_ms, message = await with_driver(
                effective_conn, lambda drv: drv.execute(req.sql, query_id=req.query_id),
                operation="query",
                query_id=req.query_id,
            )
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_time_ms=elapsed_ms,
            risk_level=risk,
            message=message,
        )

    def cancel(self, query_id: str) -> bool:
        return cancel_active_query(query_id)

    async def mutate_table(
        self, connection_id: str, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        conn = self._connections.get_connection_with_secret(connection_id)
        if not conn:
            raise ValueError(f"Connection not found: {connection_id}")
        if conn.read_only:
            raise PermissionError("Connection is read-only; table edits are blocked.")
        if conn.environment == "prod" and (req.inserts or req.updates or req.deletes) and not req.allow_destructive:
            raise PermissionError("Mutating rows on prod connection requires explicit confirmation.")
        return await with_driver(conn, lambda drv: drv.apply_table_changes(table_name, req))
