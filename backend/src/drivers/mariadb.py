from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, AsyncIterator, Callable, Iterable

from drivers.base import (
    DriverNotInstalledError,
    _format_default_sql,
    _qualify_backtick,
    _quote_backtick,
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


class MariaDbDriver:
    """Supports both MariaDB and MySQL via pymysql."""

    def __init__(self, config: ConnectionConfig) -> None:
        self._config = config

    def _connect(
        self,
        database_override: str | None = None,
        *,
        autocommit: bool = True,
        multi_statements: bool = False,
    ):
        try:
            import pymysql
        except ImportError as exc:
            raise DriverNotInstalledError(
                f"Driver '{self._config.driver}' requires 'pymysql'. Install it via /api/drivers/{self._config.driver}/install."
            ) from exc

        ssl_cfg = {"check_hostname": self._config.ssl_verify} if self._config.ssl else None
        db_name = database_override if database_override is not None else (self._config.database or None)
        kwargs: dict[str, Any] = {
            "host": self._config.host or "127.0.0.1",
            "port": self._config.port or 3306,
            "user": self._config.username or "root",
            "password": self._config.password or "",
            "database": db_name or None,
            "ssl": ssl_cfg,
            "connect_timeout": 10,
            "autocommit": autocommit,
        }
        if multi_statements:
            from pymysql.constants import CLIENT

            kwargs["client_flag"] = CLIENT.MULTI_STATEMENTS
        return pymysql.connect(**kwargs)

    def _execute_sync(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        started = time.perf_counter()
        with self._connect() as conn, conn.cursor() as cursor:
            tid = conn.thread_id()

            def _cancel() -> None:
                with self._connect("") as kill_conn, kill_conn.cursor() as kc:
                    kc.execute(f"KILL QUERY {int(tid)}")

            register_query_canceller(query_id, _cancel, connection_id=self._config.id)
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

        def _drain_results(cursor: Any) -> None:
            if cursor.description:
                cursor.fetchall()
            while cursor.nextset():
                if cursor.description:
                    cursor.fetchall()

        with self._connect(autocommit=False, multi_statements=not continue_on_error) as conn, conn.cursor() as cursor:
            if disable_foreign_keys:
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
                cursor.execute("SET UNIQUE_CHECKS = 0")
            try:
                if continue_on_error:
                    for idx, stmt in enumerate(statements, start=1):
                        if is_cancelled and is_cancelled():
                            raise RuntimeError("Cancelled by user.")
                        try:
                            cursor.execute(stmt)
                            _drain_results(cursor)
                            executed += 1
                        except Exception:
                            errors += 1
                        if idx % 25 == 0:
                            if on_progress:
                                on_progress(executed)
                            if idx % 2000 == 0:
                                conn.commit()
                    conn.commit()
                    return executed, errors

                batch: list[str] = []
                batch_bytes = 0
                batch_start = 1
                last_commit = 0
                max_batch_bytes = 512 * 1024
                max_batch_stmts = 200

                def _flush_batch() -> None:
                    nonlocal executed, last_commit
                    if not batch:
                        return
                    payload = ";\n".join(batch)
                    try:
                        cursor.execute(payload)
                        _drain_results(cursor)
                    except Exception as exc:
                        conn.rollback()
                        raise RuntimeError(f"Statement #{batch_start} failed: {exc}") from exc
                    executed += len(batch)
                    batch.clear()
                    if executed - last_commit >= 2000:
                        conn.commit()
                        last_commit = executed
                    if on_progress:
                        on_progress(executed)

                for idx, stmt in enumerate(statements, start=1):
                    if is_cancelled and is_cancelled():
                        conn.rollback()
                        raise RuntimeError("Cancelled by user.")
                    if ";" in stmt:
                        _flush_batch()
                        try:
                            cursor.execute(stmt)
                            _drain_results(cursor)
                        except Exception as exc:
                            conn.rollback()
                            raise RuntimeError(f"Statement #{idx} failed: {exc}") from exc
                        executed += 1
                        if on_progress:
                            on_progress(executed)
                        continue
                    if not batch:
                        batch_start = idx
                        batch_bytes = 0
                    batch.append(stmt)
                    batch_bytes += len(stmt) + 2
                    if len(batch) >= max_batch_stmts or batch_bytes >= max_batch_bytes:
                        _flush_batch()

                _flush_batch()
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise
            finally:
                if disable_foreign_keys:
                    try:
                        cursor.execute("SET UNIQUE_CHECKS = 1")
                        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
                        conn.commit()
                    except Exception:
                        pass
        return executed, errors

    async def execute(self, sql: str, query_id: str | None = None) -> tuple[list[str], list[list[Any]], int, str | None]:
        return await asyncio.to_thread(self._execute_sync, sql, query_id)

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
            while not queue.empty():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    break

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


