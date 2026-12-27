from __future__ import annotations

import asyncio
import sqlite3
import time
from typing import Any, AsyncIterator, Callable, Iterable

import aiosqlite

from drivers.base import (
    _format_default_sql,
    _quote_double,
    register_query_canceller,
    unregister_query_canceller,
)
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


class SqliteDriver:
    def __init__(self, path: str, connection_id: str | None = None) -> None:
        self._path = path
        self._connection_id = connection_id

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        async with aiosqlite.connect(self._path) as conn:
            def _cancel() -> None:
                raw_conn = getattr(conn, "_conn", None)
                if raw_conn is not None and hasattr(raw_conn, "interrupt"):
                    raw_conn.interrupt()

            register_query_canceller(query_id, _cancel, connection_id=self._connection_id)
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

    def _execute_script_stream_sync(
        self,
        statements: Iterable[str],
        *,
        disable_foreign_keys: bool = True,
        continue_on_error: bool = False,
        is_cancelled: Callable[[], bool] | None = None,
        on_progress: Callable[[int], None] | None = None,
    ) -> tuple[int, int]:
        executed = 0
        errors = 0
        conn = sqlite3.connect(self._path)
        try:
            if disable_foreign_keys:
                conn.execute("PRAGMA foreign_keys = OFF")
            conn.execute("PRAGMA synchronous = NORMAL")
            for idx, stmt in enumerate(statements, start=1):
                if is_cancelled and is_cancelled():
                    if not continue_on_error:
                        conn.rollback()
                    raise RuntimeError("Cancelled by user.")
                try:
                    conn.execute(stmt)
                    executed += 1
                except Exception as exc:
                    if continue_on_error:
                        errors += 1
                    else:
                        conn.rollback()
                        raise RuntimeError(f"Statement #{idx} failed: {exc}") from exc
                if on_progress and idx % 25 == 0:
                    on_progress(executed)
            conn.commit()
        finally:
            try:
                if disable_foreign_keys:
                    conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA synchronous = FULL")
            except Exception:
                pass
            conn.close()
        return executed, errors

    async def execute_script_stream(
        self,
        statements: Iterable[str],
        *,
        disable_foreign_keys: bool = True,
        continue_on_error: bool = False,
        is_cancelled: Callable[[], bool] | None = None,
        on_progress: Callable[[int], None] | None = None,
    ) -> tuple[int, int]:
        return await asyncio.to_thread(
            self._execute_script_stream_sync,
            statements,
            disable_foreign_keys=disable_foreign_keys,
            continue_on_error=continue_on_error,
            is_cancelled=is_cancelled,
            on_progress=on_progress,
        )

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


