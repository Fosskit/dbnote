from __future__ import annotations

import asyncio
import datetime as dt
import re
import shlex
import threading
import time
import uuid
from typing import Any, AsyncIterator, Awaitable, Callable, Protocol, TypeVar

import aiosqlite

from drivers.ssh_tunnel import maybe_ssh_tunnel
from models import (
    ConnectionConfig,
    ConnectionTestResult,
    ExcelColumnMapping,
    ExcelImportRequest,
    ExcelImportResult,
    ExcelNewColumnSpec,
    TableAlterRequest,
    TableColumnInfo,
    TableDetails,
    TableForeignKeyInfo,
    TableIndexInfo,
    TableMutationRequest,
    TableMutationResult,
    TableRowsPage,
    TableTriggerInfo,
    TransferStrategy,
)

T = TypeVar("T")


class DriverNotInstalledError(RuntimeError):
    """Raised when an optional database driver package has not been installed yet."""


_CANCEL_LOCK = threading.Lock()
_ACTIVE_CANCELLERS: dict[str, Callable[[], None]] = {}
_ACTIVE_QUERY_CONN: dict[str, str] = {}

MAX_CONCURRENT_PER_CONNECTION = 4
_CONN_SEMAPHORES: dict[str, asyncio.Semaphore] = {}
_LEASES_LOCK = threading.Lock()
_ACTIVE_LEASES: dict[str, dict[str, Any]] = {}


def _get_conn_semaphore(connection_id: str) -> asyncio.Semaphore:
    sem = _CONN_SEMAPHORES.get(connection_id)
    if sem is None:
        sem = asyncio.Semaphore(MAX_CONCURRENT_PER_CONNECTION)
        _CONN_SEMAPHORES[connection_id] = sem
    return sem


def list_active_leases() -> list[dict[str, Any]]:
    now = time.perf_counter()
    with _LEASES_LOCK:
        return [
            {
                **entry,
                "duration_ms": int((now - entry["started_perf"]) * 1000),
            }
            for entry in _ACTIVE_LEASES.values()
        ]


def cancel_queries_for_connection(connection_id: str) -> int:
    with _CANCEL_LOCK:
        qids = [qid for qid, cid in _ACTIVE_QUERY_CONN.items() if cid == connection_id]
    cancelled = 0
    for qid in qids:
        if cancel_active_query(qid):
            cancelled += 1
    return cancelled


def register_query_canceller(
    query_id: str | None, fn: Callable[[], None], connection_id: str | None = None
) -> None:
    if not query_id:
        return
    with _CANCEL_LOCK:
        _ACTIVE_CANCELLERS[query_id] = fn
        if connection_id:
            _ACTIVE_QUERY_CONN[query_id] = connection_id


def unregister_query_canceller(query_id: str | None) -> None:
    if not query_id:
        return
    with _CANCEL_LOCK:
        _ACTIVE_CANCELLERS.pop(query_id, None)
        _ACTIVE_QUERY_CONN.pop(query_id, None)


def cancel_active_query(query_id: str) -> bool:
    with _CANCEL_LOCK:
        fn = _ACTIVE_CANCELLERS.get(query_id)
    if not fn:
        return False
    try:
        fn()
        return True
    except Exception:
        return False


def _quote_double(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _quote_backtick(ident: str) -> str:
    return "`" + ident.replace("`", "``") + "`"


def _qualify_backtick(table_name: str, database: str | None) -> str:
    if database:
        return f"{_quote_backtick(database)}.{_quote_backtick(table_name)}"
    return _quote_backtick(table_name)


class DatabaseDriver(Protocol):
    async def execute(self, sql: str) -> tuple[list[str], list[list[Any]], int, str | None]: ...

    async def list_databases(self) -> list[str]: ...

    async def list_tables(self, database: str | None = None) -> list[str]: ...

    async def list_columns(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]: ...

    async def get_ddl(self, table_name: str, database: str | None = None) -> str: ...

    async def fetch_rows(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage: ...

    async def apply_table_changes(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult: ...


class SqliteDriver:
    def __init__(self, path: str) -> None:
        self._path = path

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        async with aiosqlite.connect(self._path) as conn:
            def _cancel() -> None:
                raw_conn = getattr(conn, "_conn", None)
                if raw_conn is not None and hasattr(raw_conn, "interrupt"):
                    raw_conn.interrupt()

            register_query_canceller(query_id, _cancel)
            try:
                cursor = await conn.execute(sql)
                if cursor.description is not None:
                    columns = [desc[0] for desc in cursor.description]
                    raw_rows = await cursor.fetchall()
                    rows = [list(r) for r in raw_rows]
                    elapsed_ms = int((time.perf_counter() - started) * 1000)
                    return columns, rows, elapsed_ms, None
                await conn.commit()
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                return [], [], elapsed_ms, f"Affected rows: {cursor.rowcount}"
            finally:
                unregister_query_canceller(query_id)

    async def list_databases(self) -> list[str]:
        return ["main"]

    async def list_tables(self, database: str | None = None) -> list[str]:
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
            rows = await cursor.fetchall()
            return [r[0] for r in rows]

    async def list_columns(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        q = _quote_double(table_name)
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(f"PRAGMA table_info({q})")
            rows = await cursor.fetchall()
            return [
                TableColumnInfo(
                    name=str(r[1]),
                    data_type=str(r[2] or "ANY"),
                    nullable=not bool(r[3]),
                    default_value=str(r[4]) if r[4] is not None else None,
                    primary_key=bool(r[5]),
                )
                for r in rows
            ]

    async def get_ddl(self, table_name: str, database: str | None = None) -> str:
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(
                "SELECT sql FROM sqlite_master WHERE name = ? AND sql IS NOT NULL LIMIT 1",
                (table_name,),
            )
            row = await cursor.fetchone()
            return str(row[0]) if row and row[0] else ""

    async def fetch_rows(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        q = _quote_double(table_name)
        safe_limit = min(max(limit, 1), 500)
        safe_offset = max(offset, 0)
        where_sql = f" WHERE {where_clause}" if where_clause and where_clause.strip() else ""
        order_sql = f" ORDER BY {order_by}" if order_by and order_by.strip() else ""
        async with aiosqlite.connect(self._path) as conn:
            count_cur = await conn.execute(f"SELECT COUNT(*) FROM {q}{where_sql}")
            count_row = await count_cur.fetchone()
            total = int(count_row[0]) if count_row else 0

            cur = await conn.execute(
                f"SELECT * FROM {q}{where_sql}{order_sql} LIMIT ? OFFSET ?",
                (safe_limit, safe_offset),
            )
            columns = [d[0] for d in (cur.description or [])]
            rows = [list(r) for r in await cur.fetchall()]
            return TableRowsPage(
                table_name=table_name,
                columns=columns,
                rows=rows,
                total_rows=total,
                offset=safe_offset,
                limit=safe_limit,
            )

    async def apply_table_changes(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        q = _quote_double(table_name)
        inserted = updated = deleted = 0
        async with aiosqlite.connect(self._path) as conn:
            for row in req.inserts:
                cols = list(row.keys())
                if not cols:
                    continue
                col_sql = ", ".join(_quote_double(c) for c in cols)
                ph_sql = ", ".join("?" for _ in cols)
                await conn.execute(f"INSERT INTO {q} ({col_sql}) VALUES ({ph_sql})", [row[c] for c in cols])
                inserted += 1
            for upd in req.updates:
                if not upd.values or not upd.where:
                    continue
                set_cols = list(upd.values.keys())
                where_cols = list(upd.where.keys())
                set_sql = ", ".join(f"{_quote_double(c)} = ?" for c in set_cols)
                where_sql = " AND ".join(
                    f"{_quote_double(c)} IS NULL" if upd.where[c] is None else f"{_quote_double(c)} = ?"
                    for c in where_cols
                )
                params = [upd.values[c] for c in set_cols] + [upd.where[c] for c in where_cols if upd.where[c] is not None]
                await conn.execute(f"UPDATE {q} SET {set_sql} WHERE {where_sql}", params)
                updated += 1
            for wh in req.deletes:
                if not wh:
                    continue
                where_cols = list(wh.keys())
                where_sql = " AND ".join(
                    f"{_quote_double(c)} IS NULL" if wh[c] is None else f"{_quote_double(c)} = ?"
                    for c in where_cols
                )
                params = [wh[c] for c in where_cols if wh[c] is not None]
                await conn.execute(f"DELETE FROM {q} WHERE {where_sql}", params)
                deleted += 1
            await conn.commit()
        return TableMutationResult(inserted=inserted, updated=updated, deleted=deleted)

    async def get_table_details(self, table_name: str, database: str | None = None) -> TableDetails:
        q = _quote_double(table_name)
        ddl = await self.get_ddl(table_name, database)
        columns = await self.list_columns(table_name, database)
        indexes: list[TableIndexInfo] = []
        fks: list[TableForeignKeyInfo] = []
        triggers: list[TableTriggerInfo] = []
        async with aiosqlite.connect(self._path) as conn:
            cur = await conn.execute(f"PRAGMA index_list({q})")
            for idx_row in await cur.fetchall():
                idx_name = str(idx_row[1])
                is_unique = bool(idx_row[2])
                origin = str(idx_row[3]) if len(idx_row) > 3 else ""
                info_cur = await conn.execute(f"PRAGMA index_info({_quote_double(idx_name)})")
                idx_cols = [str(r[2]) for r in await info_cur.fetchall() if r[2] is not None]
                indexes.append(
                    TableIndexInfo(
                        name=idx_name,
                        columns=idx_cols,
                        unique=is_unique,
                        primary=(origin == "pk"),
                        index_type="BTREE",
                    )
                )
            fk_cur = await conn.execute(f"PRAGMA foreign_key_list({q})")
            for fk_row in await fk_cur.fetchall():
                fks.append(
                    TableForeignKeyInfo(
                        name=f"fk_{table_name}_{fk_row[3]}",
                        column=str(fk_row[3]),
                        referenced_table=str(fk_row[2]),
                        referenced_column=str(fk_row[4]),
                        on_update=str(fk_row[5]) if len(fk_row) > 5 else None,
                        on_delete=str(fk_row[6]) if len(fk_row) > 6 else None,
                    )
                )
            trg_cur = await conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                (table_name,),
            )
            for t_row in await trg_cur.fetchall():
                sql_txt = str(t_row[1] or "")
                upper = sql_txt.upper()
                timing = "BEFORE" if "BEFORE " in upper else "INSTEAD OF" if "INSTEAD OF " in upper else "AFTER"
                event = "INSERT" if " INSERT " in upper else "UPDATE" if " UPDATE " in upper else "DELETE" if " DELETE " in upper else ""
                triggers.append(TableTriggerInfo(name=str(t_row[0]), timing=timing, event=event, statement=sql_txt))

        return TableDetails(
            table_name=table_name,
            database=database or "main",
            ddl=ddl,
            columns=columns,
            indexes=indexes,
            foreign_keys=fks,
            triggers=triggers,
        )

    async def alter_table(self, table_name: str, req: TableAlterRequest) -> str:
        q = _quote_double(table_name)
        sql = ""
        if req.action == "add_column":
            if not req.column_name or not req.data_type:
                raise ValueError("Column name and data type are required.")
            null_sql = "" if req.nullable else " NOT NULL"
            default_sql = f" DEFAULT {req.default_value}" if req.default_value else ""
            sql = f"ALTER TABLE {q} ADD COLUMN {_quote_double(req.column_name)} {req.data_type}{null_sql}{default_sql}"
        elif req.action == "drop_column":
            if not req.column_name:
                raise ValueError("Column name is required.")
            sql = f"ALTER TABLE {q} DROP COLUMN {_quote_double(req.column_name)}"
        elif req.action == "modify_column":
            if not req.column_name or not req.new_column_name:
                raise ValueError("Column name and new name are required.")
            sql = f"ALTER TABLE {q} RENAME COLUMN {_quote_double(req.column_name)} TO {_quote_double(req.new_column_name)}"
        elif req.action == "add_index":
            if not req.index_name or not req.index_columns:
                raise ValueError("Index name and columns are required.")
            unique_kw = "UNIQUE " if req.unique else ""
            cols = ", ".join(_quote_double(c) for c in req.index_columns)
            sql = f"CREATE {unique_kw}INDEX {_quote_double(req.index_name)} ON {q} ({cols})"
        elif req.action == "drop_index":
            if not req.index_name:
                raise ValueError("Index name is required.")
            sql = f"DROP INDEX IF EXISTS {_quote_double(req.index_name)}"
        elif req.action == "drop_trigger":
            if not req.trigger_name:
                raise ValueError("Trigger name is required.")
            sql = f"DROP TRIGGER IF EXISTS {_quote_double(req.trigger_name)}"
        else:
            raise NotImplementedError(f"Action '{req.action}' is not supported on SQLite.")

        async with aiosqlite.connect(self._path) as conn:
            await conn.execute(sql)
            await conn.commit()
        return sql

    async def fetch_all_rows_for_transfer(
        self, table_name: str, database: str | None = None
    ) -> tuple[list[str], list[list[Any]]]:
        q = _quote_double(table_name)
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(f"SELECT * FROM {q}")
            cols = [d[0] for d in (cursor.description or [])]
            rows = [list(r) for r in await cursor.fetchall()]
            return cols, rows

    async def stream_table_batches(
        self, table_name: str, database: str | None = None, batch_size: int = 500
    ) -> AsyncIterator[tuple[int, list[str], list[list[Any]]]]:
        q = _quote_double(table_name)
        step = max(50, min(batch_size, 50000))
        async with aiosqlite.connect(self._path) as conn:
            cnt_cur = await conn.execute(f"SELECT COUNT(*) FROM {q}")
            cnt_row = await cnt_cur.fetchone()
            total_rows = int(cnt_row[0]) if cnt_row and cnt_row[0] is not None else 0
            cursor = await conn.execute(f"SELECT * FROM {q}")
            cols = [d[0] for d in (cursor.description or [])]
            emitted = False
            while True:
                batch = await cursor.fetchmany(step)
                if not batch:
                    break
                emitted = True
                yield total_rows, cols, [list(r) for r in batch]
            if not emitted:
                yield total_rows, cols, []

    def create_batch_writer(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        disable_foreign_keys: bool = False,
        disable_unique_checks: bool = False,
        insert_ignore: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> "_SqliteBatchWriter":
        return _SqliteBatchWriter(
            path=self._path,
            table_name=table_name,
            strategy=strategy,
            auto_id_pk=auto_id_pk,
            new_columns=new_columns,
            mappings=mappings,
            override_ddl=override_ddl,
            disable_foreign_keys=disable_foreign_keys,
            insert_ignore=insert_ignore,
            on_progress=on_progress,
        )

    async def transfer_tabular(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        rows: list[list[Any]],
        batch_size: int = 500,
        on_progress: Callable[[int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, str | None]:
        if strategy == "replace":
            insert_verb = "INSERT OR REPLACE INTO"
        else:
            insert_verb = "INSERT INTO"

        is_create = strategy in ("create", "drop_create")
        q = _quote_double(table_name)
        ddl: str | None = None
        if is_create:
            cols = [c for c in new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            col_defs: list[str] = []
            if auto_id_pk:
                col_defs.append('"id" INTEGER PRIMARY KEY AUTOINCREMENT')
            pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
            for c in cols:
                null_sql = "" if (c.nullable and not c.primary_key) else " NOT NULL"
                col_defs.append(f"{_quote_double(c.target_name.strip())} {c.data_type}{null_sql}")
            if pk_cols and not auto_id_pk:
                pk_list = ", ".join(_quote_double(p) for p in pk_cols)
                col_defs.append(f"PRIMARY KEY ({pk_list})")
            ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + "\n)"
            target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            target_cols = [m.target_column.strip() for m in active_maps]

        col_sql = ", ".join(_quote_double(c) for c in target_cols)
        placeholders = ", ".join("?" for _ in target_cols)
        insert_sql = f"{insert_verb} {q} ({col_sql}) VALUES ({placeholders})"

        backup_name: str | None = None
        created_new = False
        async with aiosqlite.connect(self._path) as conn:
            try:
                if strategy == "drop_create":
                    cur = await conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                        (table_name,),
                    )
                    exists = await cur.fetchone()
                    if exists:
                        backup_name = f"{table_name}__bak_{int(time.time())}"
                        if on_progress:
                            on_progress(0, f"Backing up {table_name} to {backup_name}...")
                        await conn.execute(f"ALTER TABLE {q} RENAME TO {_quote_double(backup_name)}")
                elif strategy == "truncate_insert":
                    if on_progress:
                        on_progress(0, f"Truncating {table_name}...")
                    await conn.execute(f"DELETE FROM {q}")

                if ddl:
                    if on_progress:
                        on_progress(0, f"Creating table {table_name}...")
                    await conn.execute(ddl)
                    created_new = True
                    for c in new_columns:
                        if c.include and c.indexed and not c.primary_key:
                            idx_name = _quote_double(f"idx_{table_name}_{c.target_name.strip()}")
                            await conn.execute(
                                f"CREATE INDEX IF NOT EXISTS {idx_name} ON {q} ({_quote_double(c.target_name.strip())})"
                            )

                step = max(50, min(batch_size, 5000))
                inserted = 0
                for i in range(0, len(rows), step):
                    if is_cancelled and is_cancelled():
                        raise RuntimeError("Transfer cancelled by user.")
                    chunk = rows[i : i + step]
                    await conn.executemany(insert_sql, chunk)
                    inserted += len(chunk)
                    if on_progress:
                        on_progress(inserted, f"Inserted {inserted:,} / {len(rows):,} rows...")

                if backup_name:
                    if on_progress:
                        on_progress(len(rows), f"Dropping backup {backup_name}...")
                    await conn.execute(f"DROP TABLE IF EXISTS {_quote_double(backup_name)}")
                await conn.commit()
                return inserted, ddl
            except Exception:
                await conn.rollback()
                if backup_name:
                    if created_new:
                        await conn.execute(f"DROP TABLE IF EXISTS {q}")
                    await conn.execute(f"ALTER TABLE {_quote_double(backup_name)} RENAME TO {q}")
                    await conn.commit()
                raise

    async def import_excel(self, req: ExcelImportRequest, rows: list[list[Any]]) -> ExcelImportResult:
        inserted, ddl = await self.transfer_tabular(
            table_name=req.table_name,
            database=req.database,
            strategy="create" if req.mode == "create" else "append",
            auto_id_pk=req.auto_id_pk,
            new_columns=req.new_columns,
            mappings=req.mappings,
            rows=rows,
            batch_size=req.batch_size,
        )
        return ExcelImportResult(
            table_name=req.table_name,
            created_table=req.mode == "create",
            inserted_rows=inserted,
            ddl=ddl,
        )


class MariaDbDriver:
    """Supports both MariaDB and MySQL via pymysql."""

    def __init__(self, config: ConnectionConfig) -> None:
        self._config = config

    def _connect(self, database_override: str | None = None):
        try:
            import pymysql
        except ImportError as exc:
            raise DriverNotInstalledError(
                f"Driver '{self._config.driver}' requires 'pymysql'. Install it via /api/drivers/{self._config.driver}/install."
            ) from exc

        ssl_cfg = {"check_hostname": self._config.ssl_verify} if self._config.ssl else None
        db_name = database_override if database_override is not None else (self._config.database or None)
        return pymysql.connect(
            host=self._config.host or "127.0.0.1",
            port=self._config.port or 3306,
            user=self._config.username or "root",
            password=self._config.password or "",
            database=db_name or None,
            ssl=ssl_cfg,
            connect_timeout=10,
            autocommit=True,
        )

    def _execute_sync(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        with self._connect() as conn, conn.cursor() as cursor:
            tid = conn.thread_id()

            def _cancel() -> None:
                with self._connect("") as kill_conn, kill_conn.cursor() as kc:
                    kc.execute(f"KILL QUERY {int(tid)}")

            register_query_canceller(query_id, _cancel)
            try:
                cursor.execute(sql)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    rows = [list(r) for r in cursor.fetchall()]
                    elapsed_ms = int((time.perf_counter() - started) * 1000)
                    return columns, rows, elapsed_ms, None
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                return [], [], elapsed_ms, f"Affected rows: {cursor.rowcount}"
            finally:
                unregister_query_canceller(query_id)

    def _list_databases_sync(self) -> list[str]:
        with self._connect("") as conn, conn.cursor() as cursor:
            cursor.execute("SHOW DATABASES")
            return [str(row[0]) for row in cursor.fetchall()]

    def _list_tables_sync(self, database: str | None = None) -> list[str]:
        db_name = database or self._config.database
        if not db_name:
            return []
        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(f"SHOW FULL TABLES FROM {_quote_backtick(db_name)}")
            return [str(row[0]) for row in cursor.fetchall()]

    def _list_columns_sync(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(f"SHOW FULL COLUMNS FROM {q}")
            return [
                TableColumnInfo(
                    name=str(r[0]),
                    data_type=str(r[1]),
                    nullable=str(r[3]).upper() == "YES",
                    primary_key=str(r[4]).upper() == "PRI",
                    default_value=str(r[5]) if r[5] is not None else None,
                    auto_increment="auto_increment" in str(r[6] or "").lower(),
                    extra=str(r[6] or ""),
                    comment=str(r[8]) if len(r) > 8 and r[8] else None,
                )
                for r in cursor.fetchall()
            ]

    def _get_ddl_sync(self, table_name: str, database: str | None = None) -> str:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(f"SHOW CREATE TABLE {q}")
            row = cursor.fetchone()
            return str(row[1]) if row and len(row) > 1 else ""

    def _fetch_rows_sync(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        safe_limit = min(max(limit, 1), 500)
        safe_offset = max(offset, 0)
        where_sql = f" WHERE {where_clause}" if where_clause and where_clause.strip() else ""
        order_sql = f" ORDER BY {order_by}" if order_by and order_by.strip() else ""
        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM {q}{where_sql}")
            count_row = cursor.fetchone()
            total = int(count_row[0]) if count_row else 0
            cursor.execute(f"SELECT * FROM {q}{where_sql}{order_sql} LIMIT %s OFFSET %s", (safe_limit, safe_offset))
            columns = [d[0] for d in (cursor.description or [])]
            rows = [list(r) for r in cursor.fetchall()]
            return TableRowsPage(
                table_name=table_name,
                columns=columns,
                rows=rows,
                total_rows=total,
                offset=safe_offset,
                limit=safe_limit,
            )

    def _apply_table_changes_sync(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        db_name = req.database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        inserted = updated = deleted = 0
        with self._connect(db_name) as conn:
            conn.autocommit(False)
            try:
                with conn.cursor() as cursor:
                    for row in req.inserts:
                        cols = list(row.keys())
                        if not cols:
                            continue
                        col_sql = ", ".join(_quote_backtick(c) for c in cols)
                        ph_sql = ", ".join("%s" for _ in cols)
                        cursor.execute(
                            f"INSERT INTO {q} ({col_sql}) VALUES ({ph_sql})",
                            [row[c] for c in cols],
                        )
                        inserted += 1
                    for upd in req.updates:
                        if not upd.values or not upd.where:
                            continue
                        set_cols = list(upd.values.keys())
                        where_cols = list(upd.where.keys())
                        set_sql = ", ".join(f"{_quote_backtick(c)} = %s" for c in set_cols)
                        where_sql = " AND ".join(
                            f"{_quote_backtick(c)} IS NULL" if upd.where[c] is None else f"{_quote_backtick(c)} = %s"
                            for c in where_cols
                        )
                        params = [upd.values[c] for c in set_cols] + [
                            upd.where[c] for c in where_cols if upd.where[c] is not None
                        ]
                        cursor.execute(f"UPDATE {q} SET {set_sql} WHERE {where_sql}", params)
                        updated += 1
                    for wh in req.deletes:
                        if not wh:
                            continue
                        where_cols = list(wh.keys())
                        where_sql = " AND ".join(
                            f"{_quote_backtick(c)} IS NULL" if wh[c] is None else f"{_quote_backtick(c)} = %s"
                            for c in where_cols
                        )
                        params = [wh[c] for c in where_cols if wh[c] is not None]
                        cursor.execute(f"DELETE FROM {q} WHERE {where_sql}", params)
                        deleted += 1
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return TableMutationResult(inserted=inserted, updated=updated, deleted=deleted)

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        return await asyncio.to_thread(self._execute_sync, sql, query_id)

    async def list_databases(self) -> list[str]:
        return await asyncio.to_thread(self._list_databases_sync)

    async def list_tables(self, database: str | None = None) -> list[str]:
        return await asyncio.to_thread(self._list_tables_sync, database)

    async def list_columns(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        return await asyncio.to_thread(self._list_columns_sync, table_name, database)

    async def get_ddl(self, table_name: str, database: str | None = None) -> str:
        return await asyncio.to_thread(self._get_ddl_sync, table_name, database)

    async def fetch_rows(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        return await asyncio.to_thread(
            self._fetch_rows_sync, table_name, offset, limit, database, where_clause, order_by
        )

    async def apply_table_changes(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        return await asyncio.to_thread(self._apply_table_changes_sync, table_name, req)

    def _get_table_details_sync(self, table_name: str, database: str | None = None) -> TableDetails:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        ddl = self._get_ddl_sync(table_name, db_name)
        columns = self._list_columns_sync(table_name, db_name)
        indexes_map: dict[str, TableIndexInfo] = {}
        fks: list[TableForeignKeyInfo] = []
        triggers: list[TableTriggerInfo] = []

        with self._connect(db_name) as conn, conn.cursor() as cursor:
            try:
                cursor.execute(f"SHOW INDEX FROM {q}")
                for row in cursor.fetchall():
                    idx_name = str(row[2])
                    non_unique = bool(row[1])
                    col_name = str(row[4])
                    idx_type = str(row[10]) if len(row) > 10 else "BTREE"
                    if idx_name not in indexes_map:
                        indexes_map[idx_name] = TableIndexInfo(
                            name=idx_name,
                            columns=[col_name],
                            unique=not non_unique,
                            primary=(idx_name == "PRIMARY"),
                            index_type=idx_type,
                        )
                    else:
                        indexes_map[idx_name].columns.append(col_name)
            except Exception:
                pass

            if db_name:
                try:
                    cursor.execute(
                        """
                        SELECT kcu.CONSTRAINT_NAME, kcu.COLUMN_NAME, kcu.REFERENCED_TABLE_NAME,
                               kcu.REFERENCED_COLUMN_NAME, rc.UPDATE_RULE, rc.DELETE_RULE
                        FROM information_schema.KEY_COLUMN_USAGE kcu
                        LEFT JOIN information_schema.REFERENTIAL_CONSTRAINTS rc
                          ON rc.CONSTRAINT_SCHEMA = kcu.CONSTRAINT_SCHEMA
                         AND rc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
                        WHERE kcu.TABLE_SCHEMA = %s AND kcu.TABLE_NAME = %s
                          AND kcu.REFERENCED_TABLE_NAME IS NOT NULL
                        """,
                        (db_name, table_name),
                    )
                    for row in cursor.fetchall():
                        fks.append(
                            TableForeignKeyInfo(
                                name=str(row[0]),
                                column=str(row[1]),
                                referenced_table=str(row[2]),
                                referenced_column=str(row[3]),
                                on_update=str(row[4]) if row[4] else None,
                                on_delete=str(row[5]) if row[5] else None,
                            )
                        )
                except Exception:
                    pass

                try:
                    cursor.execute(f"SHOW TRIGGERS FROM {_quote_backtick(db_name)} LIKE %s", (table_name,))
                    for row in cursor.fetchall():
                        triggers.append(
                            TableTriggerInfo(
                                name=str(row[0]),
                                event=str(row[1]),
                                statement=str(row[3]),
                                timing=str(row[4]),
                            )
                        )
                except Exception:
                    pass

        return TableDetails(
            table_name=table_name,
            database=db_name,
            ddl=ddl,
            columns=columns,
            indexes=list(indexes_map.values()),
            foreign_keys=fks,
            triggers=triggers,
        )

    async def get_table_details(self, table_name: str, database: str | None = None) -> TableDetails:
        return await asyncio.to_thread(self._get_table_details_sync, table_name, database)

    def _alter_table_sync(self, table_name: str, req: TableAlterRequest) -> str:
        db_name = req.database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        sql = ""
        if req.action == "add_column":
            if not req.column_name or not req.data_type:
                raise ValueError("Column name and data type are required.")
            null_sql = " NULL" if req.nullable else " NOT NULL"
            default_sql = f" DEFAULT {req.default_value}" if req.default_value else ""
            sql = f"ALTER TABLE {q} ADD COLUMN {_quote_backtick(req.column_name)} {req.data_type}{null_sql}{default_sql}"
        elif req.action == "drop_column":
            if not req.column_name:
                raise ValueError("Column name is required.")
            sql = f"ALTER TABLE {q} DROP COLUMN {_quote_backtick(req.column_name)}"
        elif req.action == "modify_column":
            if not req.column_name or not req.data_type:
                raise ValueError("Column name and data type are required.")
            target_name = req.new_column_name or req.column_name
            null_sql = " NULL" if req.nullable else " NOT NULL"
            default_sql = f" DEFAULT {req.default_value}" if req.default_value else ""
            sql = f"ALTER TABLE {q} CHANGE COLUMN {_quote_backtick(req.column_name)} {_quote_backtick(target_name)} {req.data_type}{null_sql}{default_sql}"
        elif req.action == "add_index":
            if not req.index_name or not req.index_columns:
                raise ValueError("Index name and columns are required.")
            unique_kw = "UNIQUE " if req.unique else ""
            cols = ", ".join(_quote_backtick(c) for c in req.index_columns)
            sql = f"ALTER TABLE {q} ADD {unique_kw}INDEX {_quote_backtick(req.index_name)} ({cols})"
        elif req.action == "drop_index":
            if not req.index_name:
                raise ValueError("Index name is required.")
            if req.index_name == "PRIMARY":
                sql = f"ALTER TABLE {q} DROP PRIMARY KEY"
            else:
                sql = f"ALTER TABLE {q} DROP INDEX {_quote_backtick(req.index_name)}"
        elif req.action == "add_fk":
            if not req.fk_name or not req.fk_column or not req.ref_table or not req.ref_column:
                raise ValueError("Foreign key name, column, reference table and column are required.")
            ref_q = _qualify_backtick(req.ref_table, db_name)
            on_del = f" ON DELETE {req.on_delete}" if req.on_delete else ""
            sql = (
                f"ALTER TABLE {q} ADD CONSTRAINT {_quote_backtick(req.fk_name)} "
                f"FOREIGN KEY ({_quote_backtick(req.fk_column)}) REFERENCES {ref_q} ({_quote_backtick(req.ref_column)}){on_del}"
            )
        elif req.action == "drop_fk":
            if not req.fk_name:
                raise ValueError("Foreign key name is required.")
            sql = f"ALTER TABLE {q} DROP FOREIGN KEY {_quote_backtick(req.fk_name)}"
        elif req.action == "drop_trigger":
            if not req.trigger_name:
                raise ValueError("Trigger name is required.")
            trg_q = _qualify_backtick(req.trigger_name, db_name)
            sql = f"DROP TRIGGER IF EXISTS {trg_q}"
        else:
            raise ValueError(f"Unsupported action: {req.action}")

        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(sql)
        return sql

    async def alter_table(self, table_name: str, req: TableAlterRequest) -> str:
        return await asyncio.to_thread(self._alter_table_sync, table_name, req)

    def _fetch_all_rows_sync(
        self, table_name: str, database: str | None = None
    ) -> tuple[list[str], list[list[Any]]]:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        with self._connect(db_name) as conn, conn.cursor() as cursor:
            cursor.execute(f"SELECT * FROM {q}")
            cols = [d[0] for d in (cursor.description or [])]
            rows = [list(r) for r in cursor.fetchall()]
            return cols, rows

    async def fetch_all_rows_for_transfer(
        self, table_name: str, database: str | None = None
    ) -> tuple[list[str], list[list[Any]]]:
        return await asyncio.to_thread(self._fetch_all_rows_sync, table_name, database)

    async def stream_table_batches(
        self, table_name: str, database: str | None = None, batch_size: int = 500
    ) -> AsyncIterator[tuple[int, list[str], list[list[Any]]]]:
        import pymysql.cursors

        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        step = max(50, min(batch_size, 50000))
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=3)
        stop_event = threading.Event()

        def _put(item: tuple[str, Any]) -> None:
            fut = asyncio.run_coroutine_threadsafe(queue.put(item), loop)
            fut.result()

        def _producer() -> None:
            try:
                with self._connect(db_name) as conn:
                    with conn.cursor() as cnt_cur:
                        cnt_cur.execute(f"SELECT COUNT(*) FROM {q}")
                        cnt_row = cnt_cur.fetchone()
                        total_rows = int(cnt_row[0]) if cnt_row and cnt_row[0] is not None else 0
                    with conn.cursor(pymysql.cursors.SSCursor) as cursor:
                        cursor.execute(f"SELECT * FROM {q}")
                        cols = [d[0] for d in (cursor.description or [])]
                        emitted = False
                        while not stop_event.is_set():
                            batch = cursor.fetchmany(step)
                            if not batch:
                                break
                            emitted = True
                            _put(("batch", (total_rows, cols, [list(r) for r in batch])))
                        if not emitted and not stop_event.is_set():
                            _put(("batch", (total_rows, cols, [])))
                if not stop_event.is_set():
                    _put(("done", None))
            except Exception as exc:
                if not stop_event.is_set():
                    _put(("err", exc))

        worker = threading.Thread(target=_producer, daemon=True)
        worker.start()
        try:
            while True:
                kind, payload = await queue.get()
                if kind == "done":
                    break
                if kind == "err":
                    raise payload
                yield payload
        finally:
            stop_event.set()

    def create_batch_writer(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        disable_foreign_keys: bool = False,
        disable_unique_checks: bool = False,
        insert_ignore: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> "_MariaDbBatchWriter":
        return _MariaDbBatchWriter(
            driver=self,
            table_name=table_name,
            database=database,
            strategy=strategy,
            auto_id_pk=auto_id_pk,
            new_columns=new_columns,
            mappings=mappings,
            override_ddl=override_ddl,
            disable_foreign_keys=disable_foreign_keys,
            disable_unique_checks=disable_unique_checks,
            insert_ignore=insert_ignore,
            on_progress=on_progress,
        )

    def _transfer_tabular_sync(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        rows: list[list[Any]],
        batch_size: int = 500,
        on_progress: Callable[[int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, str | None]:
        db_name = database or self._config.database
        q = _qualify_backtick(table_name, db_name)
        is_create = strategy in ("create", "drop_create")
        ddl: str | None = None
        if is_create:
            cols = [c for c in new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            col_defs: list[str] = []
            if auto_id_pk:
                col_defs.append("`id` BIGINT NOT NULL AUTO_INCREMENT")
            pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
            for c in cols:
                null_sql = " NULL" if (c.nullable and not c.primary_key) else " NOT NULL"
                col_defs.append(f"{_quote_backtick(c.target_name.strip())} {c.data_type}{null_sql}")
            if auto_id_pk:
                col_defs.append("PRIMARY KEY (`id`)")
            elif pk_cols:
                pk_list = ", ".join(_quote_backtick(p) for p in pk_cols)
                col_defs.append(f"PRIMARY KEY ({pk_list})")
            pk_set = set(pk_cols)
            for c in cols:
                cname = c.target_name.strip()
                if c.indexed and cname not in pk_set:
                    idx_name = _quote_backtick(f"idx_{table_name}_{cname}"[:64])
                    col_defs.append(f"INDEX {idx_name} ({_quote_backtick(cname)})")
            ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + "\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
            target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            target_cols = [m.target_column.strip() for m in active_maps]

        insert_verb = "REPLACE INTO" if strategy == "replace" else "INSERT INTO"
        col_sql = ", ".join(_quote_backtick(c) for c in target_cols)
        placeholders = ", ".join("%s" for _ in target_cols)
        insert_sql = f"{insert_verb} {q} ({col_sql}) VALUES ({placeholders})"

        backup_name: str | None = None
        q_backup: str | None = None
        created_new = False

        with self._connect(db_name) as conn:
            try:
                with conn.cursor() as cursor:
                    if strategy == "drop_create":
                        cursor.execute("SHOW TABLES LIKE %s", (table_name,))
                        if cursor.fetchone():
                            backup_name = f"{table_name}__bak_{int(time.time())}"[:64]
                            q_backup = _qualify_backtick(backup_name, db_name)
                            if on_progress:
                                on_progress(0, f"Backing up {table_name} to {backup_name}...")
                            cursor.execute(f"RENAME TABLE {q} TO {q_backup}")
                    elif strategy == "truncate_insert":
                        if on_progress:
                            on_progress(0, f"Truncating {table_name}...")
                        cursor.execute(f"TRUNCATE TABLE {q}")

                    if ddl:
                        if on_progress:
                            on_progress(0, f"Creating table {table_name}...")
                        cursor.execute(ddl)
                        created_new = True

                    conn.begin()
                    step = max(50, min(batch_size, 5000))
                    inserted = 0
                    for i in range(0, len(rows), step):
                        if is_cancelled and is_cancelled():
                            raise RuntimeError("Transfer cancelled by user.")
                        chunk = rows[i : i + step]
                        cursor.executemany(insert_sql, chunk)
                        inserted += len(chunk)
                        if on_progress:
                            on_progress(inserted, f"Inserted {inserted:,} / {len(rows):,} rows...")
                    conn.commit()

                    if q_backup:
                        if on_progress:
                            on_progress(len(rows), f"Dropping backup {backup_name}...")
                        cursor.execute(f"DROP TABLE IF EXISTS {q_backup}")
                return inserted, ddl
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                if q_backup:
                    with conn.cursor() as rc:
                        if created_new:
                            rc.execute(f"DROP TABLE IF EXISTS {q}")
                        rc.execute(f"RENAME TABLE {q_backup} TO {q}")
                raise

    async def transfer_tabular(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        rows: list[list[Any]],
        batch_size: int = 500,
        on_progress: Callable[[int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, str | None]:
        return await asyncio.to_thread(
            self._transfer_tabular_sync,
            table_name=table_name,
            database=database,
            strategy=strategy,
            auto_id_pk=auto_id_pk,
            new_columns=new_columns,
            mappings=mappings,
            rows=rows,
            batch_size=batch_size,
            on_progress=on_progress,
            is_cancelled=is_cancelled,
        )

    async def import_excel(self, req: ExcelImportRequest, rows: list[list[Any]]) -> ExcelImportResult:
        inserted, ddl = await self.transfer_tabular(
            table_name=req.table_name,
            database=req.database,
            strategy="create" if req.mode == "create" else "append",
            auto_id_pk=req.auto_id_pk,
            new_columns=req.new_columns,
            mappings=req.mappings,
            rows=rows,
            batch_size=req.batch_size,
        )
        return ExcelImportResult(
            table_name=req.table_name,
            created_table=req.mode == "create",
            inserted_rows=inserted,
            ddl=ddl,
        )


class ClickHouseDriver:
    """Supports ClickHouse via clickhouse-connect (HTTP/HTTPS)."""

    def __init__(self, config: ConnectionConfig) -> None:
        self._config = config

    def _client(self, database_override: str | None = None):
        try:
            import clickhouse_connect
        except ImportError as exc:
            raise DriverNotInstalledError(
                "Driver 'clickhouse' requires 'clickhouse-connect'. Install it via /api/drivers/clickhouse/install."
            ) from exc

        return clickhouse_connect.get_client(
            host=self._config.host or "127.0.0.1",
            port=self._config.port or (8443 if self._config.ssl else 8123),
            username=self._config.username or "default",
            password=self._config.password or "",
            database=database_override or self._config.database or "default",
            secure=self._config.ssl,
            verify=self._config.ssl_verify,
            connect_timeout=10,
        )

    def _execute_sync(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        client = self._client()
        if query_id:
            safe_qid = query_id.replace("'", "")

            def _cancel() -> None:
                kill_client = self._client()
                try:
                    kill_client.command(f"KILL QUERY WHERE query_id = '{safe_qid}' SYNC")
                finally:
                    kill_client.close()

            register_query_canceller(query_id, _cancel)
        try:
            res = client.query(sql, query_id=query_id) if query_id else client.query(sql)
            columns = list(res.column_names or [])
            rows = [list(r) for r in (res.result_rows or [])]
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return columns, rows, elapsed_ms, None
        finally:
            unregister_query_canceller(query_id)
            client.close()

    def _list_databases_sync(self) -> list[str]:
        client = self._client()
        try:
            res = client.query("SHOW DATABASES")
            return [str(r[0]) for r in (res.result_rows or [])]
        finally:
            client.close()

    def _list_tables_sync(self, database: str | None = None) -> list[str]:
        db_name = database or self._config.database or "default"
        client = self._client(db_name)
        try:
            res = client.query(f"SHOW TABLES FROM {_quote_backtick(db_name)}")
            return [str(r[0]) for r in (res.result_rows or [])]
        finally:
            client.close()

    def _list_columns_sync(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        client = self._client(db_name)
        try:
            res = client.query(f"DESCRIBE TABLE {q}")
            return [
                TableColumnInfo(
                    name=str(r[0]),
                    data_type=str(r[1]),
                    nullable="Nullable(" in str(r[1]),
                    default_value=str(r[3]) if len(r) > 3 and r[3] else None,
                )
                for r in (res.result_rows or [])
            ]
        finally:
            client.close()

    def _get_ddl_sync(self, table_name: str, database: str | None = None) -> str:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        client = self._client(db_name)
        try:
            res = client.query(f"SHOW CREATE TABLE {q}")
            rows = res.result_rows or []
            return str(rows[0][0]) if rows else ""
        finally:
            client.close()

    def _fetch_rows_sync(
        self, table_name: str, offset: int, limit: int, database: str | None = None
    ) -> TableRowsPage:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        safe_limit = min(max(limit, 1), 500)
        safe_offset = max(offset, 0)
        client = self._client(db_name)
        try:
            count_res = client.query(f"SELECT count() FROM {q}")
            total = int(count_res.result_rows[0][0]) if count_res.result_rows else 0
            res = client.query(f"SELECT * FROM {q} LIMIT {safe_limit} OFFSET {safe_offset}")
            return TableRowsPage(
                table_name=table_name,
                columns=list(res.column_names or []),
                rows=[list(r) for r in (res.result_rows or [])],
                total_rows=total,
                offset=safe_offset,
                limit=safe_limit,
            )
        finally:
            client.close()

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        return await asyncio.to_thread(self._execute_sync, sql, query_id)

    async def list_databases(self) -> list[str]:
        return await asyncio.to_thread(self._list_databases_sync)

    async def list_tables(self, database: str | None = None) -> list[str]:
        return await asyncio.to_thread(self._list_tables_sync, database)

    async def list_columns(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        return await asyncio.to_thread(self._list_columns_sync, table_name, database)

    async def get_ddl(self, table_name: str, database: str | None = None) -> str:
        return await asyncio.to_thread(self._get_ddl_sync, table_name, database)

    async def fetch_rows(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        return await asyncio.to_thread(self._fetch_rows_sync, table_name, offset, limit, database)

    async def apply_table_changes(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        raise NotImplementedError("Inline table mutation is not supported for ClickHouse")

    async def get_table_details(self, table_name: str, database: str | None = None) -> TableDetails:
        ddl = await self.get_ddl(table_name, database)
        columns = await self.list_columns(table_name, database)
        return TableDetails(
            table_name=table_name,
            database=database or self._config.database or "default",
            ddl=ddl,
            columns=columns,
        )

    async def alter_table(self, table_name: str, req: TableAlterRequest) -> str:
        raise NotImplementedError("Table alteration is not supported for ClickHouse.")

    def _fetch_all_rows_sync(
        self, table_name: str, database: str | None = None
    ) -> tuple[list[str], list[list[Any]]]:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        client = self._client(db_name)
        try:
            res = client.query(f"SELECT * FROM {q}")
            return list(res.column_names or []), [list(r) for r in (res.result_rows or [])]
        finally:
            client.close()

    async def fetch_all_rows_for_transfer(
        self, table_name: str, database: str | None = None
    ) -> tuple[list[str], list[list[Any]]]:
        return await asyncio.to_thread(self._fetch_all_rows_sync, table_name, database)

    async def stream_table_batches(
        self, table_name: str, database: str | None = None, batch_size: int = 500
    ) -> AsyncIterator[tuple[int, list[str], list[list[Any]]]]:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        step = max(50, min(batch_size, 50000))
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=3)
        stop_event = threading.Event()

        def _put(item: tuple[str, Any]) -> None:
            fut = asyncio.run_coroutine_threadsafe(queue.put(item), loop)
            fut.result()

        def _producer() -> None:
            client = self._client(db_name)
            try:
                cnt_res = client.query(f"SELECT COUNT(*) FROM {q}")
                total_rows = int(cnt_res.result_rows[0][0]) if cnt_res.result_rows else 0
                with client.query_row_block_stream(f"SELECT * FROM {q}") as stream:
                    cols = list(stream.source.column_names or [])
                    buf: list[list[Any]] = []
                    emitted = False
                    for block in stream:
                        if stop_event.is_set():
                            break
                        for row in block:
                            buf.append(list(row))
                            if len(buf) >= step:
                                emitted = True
                                _put(("batch", (total_rows, cols, buf)))
                                buf = []
                                if stop_event.is_set():
                                    break
                    if buf and not stop_event.is_set():
                        emitted = True
                        _put(("batch", (total_rows, cols, buf)))
                    if not emitted and not stop_event.is_set():
                        _put(("batch", (total_rows, cols, [])))
                if not stop_event.is_set():
                    _put(("done", None))
            except Exception as exc:
                if not stop_event.is_set():
                    _put(("err", exc))
            finally:
                client.close()

        worker = threading.Thread(target=_producer, daemon=True)
        worker.start()
        try:
            while True:
                kind, payload = await queue.get()
                if kind == "done":
                    break
                if kind == "err":
                    raise payload
                yield payload
        finally:
            stop_event.set()

    def create_batch_writer(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        disable_foreign_keys: bool = False,
        disable_unique_checks: bool = False,
        insert_ignore: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> "_ClickHouseBatchWriter":
        return _ClickHouseBatchWriter(
            driver=self,
            table_name=table_name,
            database=database,
            strategy=strategy,
            auto_id_pk=auto_id_pk,
            new_columns=new_columns,
            mappings=mappings,
            override_ddl=override_ddl,
            on_progress=on_progress,
        )

    def _transfer_tabular_sync(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        rows: list[list[Any]],
        batch_size: int = 500,
        on_progress: Callable[[int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, str | None]:
        if strategy == "replace":
            raise NotImplementedError("REPLACE strategy is not supported for ClickHouse.")
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        is_create = strategy in ("create", "drop_create")
        ddl: str | None = None
        if is_create:
            cols = [c for c in new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            col_defs: list[str] = []
            for c in cols:
                col_type = f"Nullable({c.data_type})" if (c.nullable and not c.primary_key and not c.data_type.startswith("Nullable")) else c.data_type
                col_defs.append(f"{_quote_backtick(c.target_name.strip())} {col_type}")
            pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
            order_by = ", ".join(_quote_backtick(p) for p in pk_cols) if pk_cols else "tuple()"
            ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + f"\n) ENGINE = MergeTree() ORDER BY ({order_by})"
            target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            target_cols = [m.target_column.strip() for m in active_maps]

        client = self._client(db_name)
        backup_name: str | None = None
        q_backup: str | None = None
        created_new = False
        try:
            if strategy == "drop_create":
                exists_res = client.query(f"EXISTS TABLE {q}")
                if exists_res.result_rows and exists_res.result_rows[0][0]:
                    backup_name = f"{table_name}__bak_{int(time.time())}"
                    q_backup = _qualify_backtick(backup_name, db_name)
                    if on_progress:
                        on_progress(0, f"Backing up {table_name} to {backup_name}...")
                    client.command(f"RENAME TABLE {q} TO {q_backup}")
            elif strategy == "truncate_insert":
                client.command(f"TRUNCATE TABLE {q}")

            if ddl:
                client.command(ddl)
                created_new = True

            step = max(50, min(batch_size, 5000))
            inserted = 0
            for i in range(0, len(rows), step):
                if is_cancelled and is_cancelled():
                    raise RuntimeError("Transfer cancelled by user.")
                chunk = rows[i : i + step]
                client.insert(table_name, chunk, column_names=target_cols)
                inserted += len(chunk)
                if on_progress:
                    on_progress(inserted, f"Inserted {inserted:,} / {len(rows):,} rows...")

            if q_backup:
                client.command(f"DROP TABLE IF EXISTS {q_backup}")
            return inserted, ddl
        except Exception:
            if q_backup:
                if created_new:
                    client.command(f"DROP TABLE IF EXISTS {q}")
                client.command(f"RENAME TABLE {q_backup} TO {q}")
            raise
        finally:
            client.close()

    async def transfer_tabular(
        self,
        *,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        rows: list[list[Any]],
        batch_size: int = 500,
        on_progress: Callable[[int, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> tuple[int, str | None]:
        return await asyncio.to_thread(
            self._transfer_tabular_sync,
            table_name=table_name,
            database=database,
            strategy=strategy,
            auto_id_pk=auto_id_pk,
            new_columns=new_columns,
            mappings=mappings,
            rows=rows,
            batch_size=batch_size,
            on_progress=on_progress,
            is_cancelled=is_cancelled,
        )

    async def import_excel(self, req: ExcelImportRequest, rows: list[list[Any]]) -> ExcelImportResult:
        inserted, ddl = await self.transfer_tabular(
            table_name=req.table_name,
            database=req.database,
            strategy="create" if req.mode == "create" else "append",
            auto_id_pk=req.auto_id_pk,
            new_columns=req.new_columns,
            mappings=req.mappings,
            rows=rows,
            batch_size=req.batch_size,
        )
        return ExcelImportResult(
            table_name=req.table_name,
            created_table=req.mode == "create",
            inserted_rows=inserted,
            ddl=ddl,
        )


class RedisDriver:
    """Supports Redis commands (e.g. PING, INFO, KEYS *, GET foo, SCAN 0)."""

    def __init__(self, config: ConnectionConfig) -> None:
        self._config = config

    def _client(self, database_override: str | None = None):
        try:
            import redis
        except ImportError as exc:
            raise DriverNotInstalledError(
                "Driver 'redis' requires 'redis'. Install it via /api/drivers/redis/install."
            ) from exc

        db_raw = database_override if database_override is not None else self._config.database
        db_idx = int(db_raw or 0)
        return redis.Redis(
            host=self._config.host or "127.0.0.1",
            port=self._config.port or 6379,
            db=db_idx,
            username=self._config.username or None,
            password=self._config.password or None,
            ssl=self._config.ssl,
            decode_responses=True,
            socket_connect_timeout=10,
        )

    def _execute_sync(self, command_text: str) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        client = self._client()
        try:
            lines = [
                ln.strip()
                for ln in command_text.splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            if not lines:
                return [], [], 0, "Empty Redis command"
            last_result: Any = None
            for line in lines:
                args = shlex.split(line)
                last_result = client.execute_command(*args)

            elapsed_ms = int((time.perf_counter() - started) * 1000)
            if isinstance(last_result, dict):
                rows = [[k, v] for k, v in last_result.items()]
                return ["key", "value"], rows, elapsed_ms, None
            if isinstance(last_result, (list, tuple, set)):
                rows = [[idx, item] for idx, item in enumerate(last_result)]
                return ["index", "value"], rows, elapsed_ms, None
            return ["result"], [[last_result]], elapsed_ms, None
        finally:
            client.close()

    def _list_tables_sync(self, database: str | None = None) -> list[str]:
        client = self._client(database)
        try:
            _, keys = client.scan(cursor=0, count=200)
            return [str(k) for k in keys]
        finally:
            client.close()

    def _fetch_rows_sync(self, key_name: str, database: str | None = None) -> TableRowsPage:
        client = self._client(database)
        try:
            key_type = str(client.type(key_name))
            ttl = client.ttl(key_name)
            val = client.get(key_name) if key_type == "string" else f"<{key_type}>"
            return TableRowsPage(
                table_name=key_name,
                columns=["key", "type", "ttl", "value"],
                rows=[[key_name, key_type, ttl, val]],
                total_rows=1,
                offset=0,
                limit=1,
            )
        finally:
            client.close()

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        return await asyncio.to_thread(self._execute_sync, sql)

    async def list_databases(self) -> list[str]:
        return [str(i) for i in range(16)]

    async def list_tables(self, database: str | None = None) -> list[str]:
        return await asyncio.to_thread(self._list_tables_sync, database)

    async def list_columns(self, table_name: str, database: str | None = None) -> list[TableColumnInfo]:
        return [
            TableColumnInfo(name="key", data_type="string", nullable=False, primary_key=True),
            TableColumnInfo(name="type", data_type="string", nullable=False),
            TableColumnInfo(name="ttl", data_type="integer", nullable=False),
            TableColumnInfo(name="value", data_type="any", nullable=True),
        ]

    async def get_ddl(self, table_name: str, database: str | None = None) -> str:
        return f"-- Redis key: {table_name}"

    async def fetch_rows(
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        return await asyncio.to_thread(self._fetch_rows_sync, table_name, database)

    async def apply_table_changes(
        self, table_name: str, req: TableMutationRequest
    ) -> TableMutationResult:
        raise NotImplementedError("Inline table mutation is not supported for Redis")


def open_driver(config: ConnectionConfig) -> DatabaseDriver:
    if config.driver == "sqlite":
        return SqliteDriver(config.database_path or ":memory:")
    if config.driver in ("mariadb", "mysql"):
        return MariaDbDriver(config)
    if config.driver == "clickhouse":
        return ClickHouseDriver(config)
    if config.driver == "redis":
        return RedisDriver(config)
    raise NotImplementedError(f"Driver '{config.driver}' is planned for a future phase")


async def with_driver(
    config: ConnectionConfig,
    fn: Callable[[DatabaseDriver], Awaitable[T]],
    operation: str = "operation",
    query_id: str | None = None,
) -> T:
    sem = _get_conn_semaphore(config.id)
    async with sem:
        lease_id = f"lease-{uuid.uuid4().hex[:10]}"
        started_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        with _LEASES_LOCK:
            _ACTIVE_LEASES[lease_id] = {
                "session_id": lease_id,
                "connection_id": config.id,
                "connection_name": config.name,
                "driver": config.driver,
                "host": config.host or config.database_path,
                "database": config.database,
                "kind": "operation",
                "status": "running",
                "started_at": started_iso,
                "started_perf": time.perf_counter(),
                "query_id": query_id,
                "operation": operation,
            }
        try:
            async with maybe_ssh_tunnel(config) as effective_config:
                driver = open_driver(effective_config)
                return await fn(driver)
        finally:
            with _LEASES_LOCK:
                _ACTIVE_LEASES.pop(lease_id, None)


async def test_connection(config: ConnectionConfig) -> ConnectionTestResult:
    started = time.perf_counter()
    try:
        probe_sql = "PING" if config.driver == "redis" else "SELECT 1"
        await with_driver(config, lambda drv: drv.execute(probe_sql))
        latency_ms = int((time.perf_counter() - started) * 1000)
        return ConnectionTestResult(ok=True, latency_ms=latency_ms, message="Connection successful")
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return ConnectionTestResult(ok=False, latency_ms=latency_ms, message=str(exc))


def _format_default_sql(default_val: str | None) -> str:
    if default_val is None:
        return ""
    up = default_val.strip().upper()
    if up in ("NULL", "CURRENT_TIMESTAMP", "CURRENT_TIMESTAMP()", "NOW()", "CURRENT_DATE", "TRUE", "FALSE"):
        return f" DEFAULT {default_val.strip()}"
    if re.fullmatch(r"-?\d+(\.\d+)?", default_val.strip()):
        return f" DEFAULT {default_val.strip()}"
    escaped = default_val.replace("'", "''")
    return f" DEFAULT '{escaped}'"


def _rewrite_create_table_ddl(
    source_ddl: str,
    target_table: str,
    target_database: str | None,
    driver: str,
) -> str:
    if driver == "sqlite":
        q_target = _quote_double(target_table)
    elif driver in ("mysql", "mariadb", "clickhouse"):
        q_target = _qualify_backtick(target_table, target_database)
    else:
        q_target = _quote_double(target_table)
    pattern = re.compile(
        r"^(\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)(?:[`\"][^`\"]+[`\"]\s*\.\s*)?[`\"]?[^`\"\s(]+[`\"]?",
        re.IGNORECASE,
    )
    rewritten, count = pattern.subn(rf"\1{q_target}", source_ddl.strip(), count=1)
    return rewritten if count > 0 else source_ddl


class _SqliteBatchWriter:
    def __init__(
        self,
        *,
        path: str,
        table_name: str,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        disable_foreign_keys: bool = False,
        insert_ignore: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        self._path = path
        self._table_name = table_name
        self._strategy = strategy
        self._auto_id_pk = auto_id_pk
        self._new_columns = new_columns
        self._mappings = mappings
        self._override_ddl = override_ddl
        self._disable_foreign_keys = disable_foreign_keys
        self._insert_ignore = insert_ignore
        self._on_progress = on_progress
        self._conn: aiosqlite.Connection | None = None
        self._backup_name: str | None = None
        self._created_new = False
        self._insert_sql = ""
        self.ddl: str | None = None
        self.inserted = 0

    async def prepare(self) -> None:
        q = _quote_double(self._table_name)
        if self._strategy == "replace":
            insert_verb = "INSERT OR REPLACE INTO"
        elif self._insert_ignore:
            insert_verb = "INSERT OR IGNORE INTO"
        else:
            insert_verb = "INSERT INTO"
        is_create = self._strategy in ("create", "drop_create")
        if is_create:
            cols = [c for c in self._new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            if self._override_ddl and self._override_ddl.strip():
                self.ddl = self._override_ddl.strip()
            else:
                col_defs: list[str] = []
                if self._auto_id_pk:
                    col_defs.append('"id" INTEGER PRIMARY KEY AUTOINCREMENT')
                pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
                single_ai_pk = not self._auto_id_pk and len(pk_cols) == 1 and any(c.primary_key and c.auto_increment for c in cols)
                for c in cols:
                    if single_ai_pk and c.primary_key and c.auto_increment:
                        col_defs.append(f"{_quote_double(c.target_name.strip())} INTEGER PRIMARY KEY AUTOINCREMENT")
                    else:
                        null_sql = "" if (c.nullable and not c.primary_key) else " NOT NULL"
                        def_sql = _format_default_sql(c.default_value)
                        col_defs.append(f"{_quote_double(c.target_name.strip())} {c.data_type}{null_sql}{def_sql}")
                if pk_cols and not self._auto_id_pk and not single_ai_pk:
                    col_defs.append(f"PRIMARY KEY ({', '.join(_quote_double(p) for p in pk_cols)})")
                self.ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + "\n)"
            target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in self._mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            target_cols = [m.target_column.strip() for m in active_maps]

        col_sql = ", ".join(_quote_double(c) for c in target_cols)
        placeholders = ", ".join("?" for _ in target_cols)
        self._insert_sql = f"{insert_verb} {q} ({col_sql}) VALUES ({placeholders})"

        self._conn = await aiosqlite.connect(self._path)
        await self._conn.execute("PRAGMA synchronous = NORMAL")
        if self._disable_foreign_keys:
            await self._conn.execute("PRAGMA foreign_keys = OFF")
        if self._strategy == "drop_create":
            cur = await self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (self._table_name,)
            )
            if await cur.fetchone():
                self._backup_name = f"{self._table_name}__bak_{int(time.time())}"
                if self._on_progress:
                    self._on_progress(0, f"Backing up {self._table_name}...")
                await self._conn.execute(f"ALTER TABLE {q} RENAME TO {_quote_double(self._backup_name)}")
        elif self._strategy == "truncate_insert":
            if self._on_progress:
                self._on_progress(0, f"Truncating {self._table_name}...")
            await self._conn.execute(f"DELETE FROM {q}")

        if self.ddl:
            if self._on_progress:
                self._on_progress(0, f"Creating table {self._table_name}...")
            await self._conn.execute(self.ddl)
            self._created_new = True
            if not self._override_ddl:
                for c in self._new_columns:
                    if c.include and c.indexed and not c.primary_key:
                        idx_name = _quote_double(f"idx_{self._table_name}_{c.target_name.strip()}")
                        await self._conn.execute(
                            f"CREATE INDEX IF NOT EXISTS {idx_name} ON {q} ({_quote_double(c.target_name.strip())})"
                        )

    async def write_batch(self, rows: list[list[Any]]) -> int:
        if not self._conn or not rows:
            return self.inserted
        await self._conn.executemany(self._insert_sql, rows)
        self.inserted += len(rows)
        return self.inserted

    async def commit(self) -> None:
        if not self._conn:
            return
        try:
            if self._backup_name:
                await self._conn.execute(f"DROP TABLE IF EXISTS {_quote_double(self._backup_name)}")
            await self._conn.commit()
        finally:
            await self._conn.close()
            self._conn = None

    async def abort(self) -> None:
        if not self._conn:
            return
        try:
            await self._conn.rollback()
            if self._backup_name:
                q = _quote_double(self._table_name)
                if self._created_new:
                    await self._conn.execute(f"DROP TABLE IF EXISTS {q}")
                await self._conn.execute(f"ALTER TABLE {_quote_double(self._backup_name)} RENAME TO {q}")
                await self._conn.commit()
        finally:
            await self._conn.close()
            self._conn = None


class _MariaDbBatchWriter:
    def __init__(
        self,
        *,
        driver: MariaDbDriver,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        disable_foreign_keys: bool = False,
        disable_unique_checks: bool = False,
        insert_ignore: bool = False,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        self._driver = driver
        self._table_name = table_name
        self._db_name = database or driver._config.database
        self._strategy = strategy
        self._auto_id_pk = auto_id_pk
        self._new_columns = new_columns
        self._mappings = mappings
        self._override_ddl = override_ddl
        self._disable_foreign_keys = disable_foreign_keys
        self._disable_unique_checks = disable_unique_checks
        self._insert_ignore = insert_ignore
        self._on_progress = on_progress
        self._conn: Any = None
        self._q_backup: str | None = None
        self._created_new = False
        self._insert_sql = ""
        self.ddl: str | None = None
        self.inserted = 0

    def _prepare_sync(self) -> None:
        q = _qualify_backtick(self._table_name, self._db_name)
        is_create = self._strategy in ("create", "drop_create")
        if is_create:
            cols = [c for c in self._new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            if self._override_ddl and self._override_ddl.strip():
                self.ddl = self._override_ddl.strip()
            else:
                col_defs: list[str] = []
                if self._auto_id_pk:
                    col_defs.append("`id` BIGINT NOT NULL AUTO_INCREMENT")
                pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
                for c in cols:
                    null_sql = " NULL" if (c.nullable and not c.primary_key) else " NOT NULL"
                    ai_sql = " AUTO_INCREMENT" if (c.auto_increment and not self._auto_id_pk) else ""
                    def_sql = _format_default_sql(c.default_value) if not c.auto_increment else ""
                    extra_low = (c.extra or "").lower()
                    on_upd = " ON UPDATE CURRENT_TIMESTAMP" if "on update current_timestamp" in extra_low else ""
                    cmt_sql = f" COMMENT '{c.comment.replace(chr(39), chr(39)*2)}'" if c.comment else ""
                    col_defs.append(
                        f"{_quote_backtick(c.target_name.strip())} {c.data_type}{null_sql}{def_sql}{on_upd}{ai_sql}{cmt_sql}"
                    )
                if self._auto_id_pk:
                    col_defs.append("PRIMARY KEY (`id`)")
                elif pk_cols:
                    col_defs.append(f"PRIMARY KEY ({', '.join(_quote_backtick(p) for p in pk_cols)})")
                for c in cols:
                    if c.indexed and not c.primary_key:
                        col_defs.append(
                            f"INDEX {_quote_backtick(f'idx_{c.target_name.strip()}')} ({_quote_backtick(c.target_name.strip())})"
                        )
                self.ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + "\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
            target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in self._mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            target_cols = [m.target_column.strip() for m in active_maps]

        if self._strategy == "replace":
            insert_verb = "REPLACE INTO"
        elif self._insert_ignore:
            insert_verb = "INSERT IGNORE INTO"
        else:
            insert_verb = "INSERT INTO"
        col_sql = ", ".join(_quote_backtick(c) for c in target_cols)
        placeholders = ", ".join("%s" for _ in target_cols)
        self._insert_sql = f"{insert_verb} {q} ({col_sql}) VALUES ({placeholders})"

        self._conn = self._driver._connect(self._db_name)
        self._conn.autocommit(False)
        with self._conn.cursor() as cursor:
            if self._disable_foreign_keys:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
            if self._disable_unique_checks:
                cursor.execute("SET UNIQUE_CHECKS = 0")
            if self._strategy == "drop_create":
                cursor.execute("SHOW TABLES LIKE %s", (self._table_name,))
                if cursor.fetchone():
                    backup_name = f"{self._table_name}__bak_{int(time.time())}"
                    self._q_backup = _qualify_backtick(backup_name, self._db_name)
                    if self._on_progress:
                        self._on_progress(0, f"Backing up {self._table_name}...")
                    cursor.execute(f"RENAME TABLE {q} TO {self._q_backup}")
            elif self._strategy == "truncate_insert":
                if self._on_progress:
                    self._on_progress(0, f"Truncating {self._table_name}...")
                cursor.execute(f"TRUNCATE TABLE {q}")

            if self.ddl:
                if self._on_progress:
                    self._on_progress(0, f"Creating table {self._table_name}...")
                cursor.execute(self.ddl)
                self._created_new = True
        self._conn.begin()

    def _write_batch_sync(self, rows: list[list[Any]]) -> int:
        if not self._conn or not rows:
            return self.inserted
        with self._conn.cursor() as cursor:
            cursor.executemany(self._insert_sql, rows)
        self.inserted += len(rows)
        return self.inserted

    def _commit_sync(self) -> None:
        if not self._conn:
            return
        try:
            self._conn.commit()
            if self._q_backup:
                with self._conn.cursor() as cursor:
                    cursor.execute(f"DROP TABLE IF EXISTS {self._q_backup}")
                self._conn.commit()
        finally:
            self._conn.close()
            self._conn = None

    def _abort_sync(self) -> None:
        if not self._conn:
            return
        try:
            try:
                self._conn.rollback()
            except Exception:
                pass
            if self._q_backup:
                q = _qualify_backtick(self._table_name, self._db_name)
                with self._conn.cursor() as rc:
                    if self._created_new:
                        rc.execute(f"DROP TABLE IF EXISTS {q}")
                    rc.execute(f"RENAME TABLE {self._q_backup} TO {q}")
                self._conn.commit()
        finally:
            self._conn.close()
            self._conn = None

    async def prepare(self) -> None:
        await asyncio.to_thread(self._prepare_sync)

    async def write_batch(self, rows: list[list[Any]]) -> int:
        return await asyncio.to_thread(self._write_batch_sync, rows)

    async def commit(self) -> None:
        await asyncio.to_thread(self._commit_sync)

    async def abort(self) -> None:
        await asyncio.to_thread(self._abort_sync)


class _ClickHouseBatchWriter:
    def __init__(
        self,
        *,
        driver: ClickHouseDriver,
        table_name: str,
        database: str | None,
        strategy: TransferStrategy,
        auto_id_pk: bool,
        new_columns: list[ExcelNewColumnSpec],
        mappings: list[ExcelColumnMapping],
        override_ddl: str | None = None,
        on_progress: Callable[[int, str], None] | None = None,
    ) -> None:
        self._driver = driver
        self._table_name = table_name
        self._db_name = database or driver._config.database or "default"
        self._strategy = strategy
        self._auto_id_pk = auto_id_pk
        self._new_columns = new_columns
        self._mappings = mappings
        self._override_ddl = override_ddl
        self._on_progress = on_progress
        self._client: Any = None
        self._q_backup: str | None = None
        self._created_new = False
        self._target_cols: list[str] = []
        self.ddl: str | None = None
        self.inserted = 0

    def _prepare_sync(self) -> None:
        if self._strategy == "replace":
            raise NotImplementedError("REPLACE strategy is not supported for ClickHouse.")
        q = _qualify_backtick(self._table_name, self._db_name)
        is_create = self._strategy in ("create", "drop_create")
        if is_create:
            cols = [c for c in self._new_columns if c.include and c.target_name.strip()]
            if not cols:
                raise ValueError("Select at least one column to create.")
            if self._override_ddl and self._override_ddl.strip():
                self.ddl = self._override_ddl.strip()
            else:
                col_defs = []
                for c in cols:
                    col_type = (
                        f"Nullable({c.data_type})"
                        if (c.nullable and not c.primary_key and not c.data_type.startswith("Nullable"))
                        else c.data_type
                    )
                    col_defs.append(f"{_quote_backtick(c.target_name.strip())} {col_type}")
                pk_cols = [c.target_name.strip() for c in cols if c.primary_key]
                order_by = ", ".join(_quote_backtick(p) for p in pk_cols) if pk_cols else "tuple()"
                self.ddl = f"CREATE TABLE {q} (\n  " + ",\n  ".join(col_defs) + f"\n) ENGINE = MergeTree() ORDER BY ({order_by})"
            self._target_cols = [c.target_name.strip() for c in cols]
        else:
            active_maps = [m for m in self._mappings if m.target_column.strip()]
            if not active_maps:
                raise ValueError("Map at least one source column to a target table column.")
            self._target_cols = [m.target_column.strip() for m in active_maps]

        self._client = self._driver._client(self._db_name)
        if self._strategy == "drop_create":
            exists_res = self._client.query(f"EXISTS TABLE {q}")
            if exists_res.result_rows and exists_res.result_rows[0][0]:
                backup_name = f"{self._table_name}__bak_{int(time.time())}"
                self._q_backup = _qualify_backtick(backup_name, self._db_name)
                if self._on_progress:
                    self._on_progress(0, f"Backing up {self._table_name}...")
                self._client.command(f"RENAME TABLE {q} TO {self._q_backup}")
        elif self._strategy == "truncate_insert":
            self._client.command(f"TRUNCATE TABLE {q}")

        if self.ddl:
            self._client.command(self.ddl)
            self._created_new = True

    def _write_batch_sync(self, rows: list[list[Any]]) -> int:
        if not self._client or not rows:
            return self.inserted
        self._client.insert(self._table_name, rows, column_names=self._target_cols)
        self.inserted += len(rows)
        return self.inserted

    def _commit_sync(self) -> None:
        if not self._client:
            return
        try:
            if self._q_backup:
                self._client.command(f"DROP TABLE IF EXISTS {self._q_backup}")
        finally:
            self._client.close()
            self._client = None

    def _abort_sync(self) -> None:
        if not self._client:
            return
        try:
            if self._q_backup:
                q = _qualify_backtick(self._table_name, self._db_name)
                if self._created_new:
                    self._client.command(f"DROP TABLE IF EXISTS {q}")
                self._client.command(f"RENAME TABLE {self._q_backup} TO {q}")
        finally:
            self._client.close()
            self._client = None

    async def prepare(self) -> None:
        await asyncio.to_thread(self._prepare_sync)

    async def write_batch(self, rows: list[list[Any]]) -> int:
        return await asyncio.to_thread(self._write_batch_sync, rows)

    async def commit(self) -> None:
        await asyncio.to_thread(self._commit_sync)

    async def abort(self) -> None:
        await asyncio.to_thread(self._abort_sync)


async def stream_transfer_table(
    *,
    source_config: ConnectionConfig,
    source_table: str,
    source_database: str | None,
    target_config: ConnectionConfig,
    target_table: str,
    target_database: str | None,
    strategy: TransferStrategy,
    auto_id_pk: bool = False,
    batch_size: int = 500,
    clone_source_ddl: bool = False,
    disable_foreign_keys: bool = False,
    disable_unique_checks: bool = False,
    insert_ignore: bool = False,
    new_columns: list[ExcelNewColumnSpec] | None = None,
    mappings: list[ExcelColumnMapping] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[int, str | None]:
    """Stream rows in batches from source driver directly into target driver without loading the whole table."""
    from formats.excel_import import infer_column_type, sanitize_sql_identifier

    eff_src = source_config.model_copy(update={"database": source_database}) if source_database else source_config
    eff_tgt = target_config.model_copy(update={"database": target_database}) if target_database else target_config

    async def _run(src_drv: Any, tgt_drv: Any) -> tuple[int, str | None]:
        is_create = strategy in ("create", "drop_create")
        override_ddl: str | None = None
        if is_create and clone_source_ddl and source_config.driver == target_config.driver:
            try:
                raw_ddl = await src_drv.get_ddl(source_table, source_database)
                if raw_ddl and not raw_ddl.strip().startswith("--"):
                    override_ddl = _rewrite_create_table_ddl(
                        raw_ddl, target_table, target_database, target_config.driver
                    )
            except Exception:
                override_ddl = None

        writer: Any = None
        indices: list[int] = []
        try:
            async for total_rows, cols, batch in src_drv.stream_table_batches(
                source_table, source_database, batch_size=batch_size
            ):
                if is_cancelled and is_cancelled():
                    raise RuntimeError("Transfer cancelled by user.")
                if writer is None:
                    eff_new_cols = list(new_columns or [])
                    eff_maps = list(mappings or [])
                    if is_create and not eff_new_cols:
                        src_col_meta: dict[str, TableColumnInfo] = {}
                        try:
                            for cm in await src_drv.list_columns(source_table, source_database):
                                src_col_meta[cm.name] = cm
                        except Exception:
                            pass
                        for c_idx, col_name in enumerate(cols):
                            cm = src_col_meta.get(col_name)
                            if cm and source_config.driver == target_config.driver:
                                data_type = cm.data_type
                            else:
                                sample = [r[c_idx] if c_idx < len(r) else None for r in batch[:200]]
                                data_type = infer_column_type(sample, target_config.driver)
                            eff_new_cols.append(
                                ExcelNewColumnSpec(
                                    source_index=c_idx,
                                    source_name=col_name,
                                    target_name=col_name if (cm and source_config.driver == target_config.driver) else sanitize_sql_identifier(col_name, fallback=f"col_{c_idx + 1}"),
                                    data_type=data_type,
                                    nullable=cm.nullable if cm else True,
                                    primary_key=cm.primary_key if cm else False,
                                    indexed=False,
                                    include=True,
                                    auto_increment=cm.auto_increment if cm else False,
                                    default_value=cm.default_value if cm else None,
                                    extra=cm.extra if cm else "",
                                    comment=cm.comment if cm else None,
                                )
                            )
                    elif not is_create and not eff_maps:
                        eff_maps = [ExcelColumnMapping(source_index=i, target_column=c) for i, c in enumerate(cols)]

                    indices = (
                        [c.source_index for c in eff_new_cols if c.include and c.target_name.strip()]
                        if is_create
                        else [m.source_index for m in eff_maps if m.target_column.strip()]
                    )
                    if not indices:
                        raise ValueError("Select or map at least one column.")

                    writer = tgt_drv.create_batch_writer(
                        table_name=target_table,
                        database=target_database,
                        strategy=strategy,
                        auto_id_pk=auto_id_pk,
                        new_columns=eff_new_cols,
                        mappings=eff_maps,
                        override_ddl=override_ddl,
                        disable_foreign_keys=disable_foreign_keys,
                        disable_unique_checks=disable_unique_checks,
                        insert_ignore=insert_ignore,
                        on_progress=lambda p, msg: on_progress(p, total_rows, msg) if on_progress else None,
                    )
                    await writer.prepare()

                if batch:
                    projected = [[r[idx] if idx < len(r) else None for idx in indices] for r in batch]
                    inserted = await writer.write_batch(projected)
                    if on_progress:
                        on_progress(
                            inserted,
                            total_rows,
                            f"Streamed {inserted:,} / {total_rows:,} rows..." if total_rows else f"Streamed {inserted:,} rows...",
                        )

            if writer is None:
                return 0, None
            await writer.commit()
            return writer.inserted, writer.ddl
        except Exception:
            if writer is not None:
                await writer.abort()
            raise

    return await with_driver(
        eff_src,
        lambda src_drv: with_driver(
            eff_tgt,
            lambda tgt_drv: _run(src_drv, tgt_drv),
            operation="transfer_write",
        ),
        operation="transfer_read",
    )
