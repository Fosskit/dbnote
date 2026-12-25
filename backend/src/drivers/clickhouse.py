from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, AsyncIterator, Callable, Iterable, Iterable

from drivers.base import (
    DriverNotInstalledError,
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

            register_query_canceller(query_id, _cancel, connection_id=self._config.id)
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
        self,
        table_name: str,
        offset: int,
        limit: int,
        database: str | None = None,
        where_clause: str | None = None,
        order_by: str | None = None,
    ) -> TableRowsPage:
        db_name = database or self._config.database or "default"
        q = _qualify_backtick(table_name, db_name)
        safe_limit = min(max(limit, 1), 500)
        safe_offset = max(offset, 0)
        where_sql = f" WHERE {where_clause}" if where_clause and where_clause.strip() else ""
        order_sql = f" ORDER BY {order_by}" if order_by and order_by.strip() else ""
        client = self._client(db_name)
        try:
            count_res = client.query(f"SELECT count() FROM {q}{where_sql}")
            total = int(count_res.result_rows[0][0]) if count_res.result_rows else 0
            res = client.query(f"SELECT * FROM {q}{where_sql}{order_sql} LIMIT {safe_limit} OFFSET {safe_offset}")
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
        client = self._client()
        try:
            for idx, stmt in enumerate(statements, start=1):
                if is_cancelled and is_cancelled():
                    raise RuntimeError("Cancelled by user.")
                try:
                    client.command(stmt)
                    executed += 1
                except Exception as exc:
                    if continue_on_error:
                        errors += 1
                    else:
                        raise RuntimeError(f"Statement #{idx} failed: {exc}") from exc
                if on_progress and idx % 25 == 0:
                    on_progress(executed)
        finally:
            client.close()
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
        client = self._client()
        try:
            for idx, stmt in enumerate(statements, start=1):
                if is_cancelled and is_cancelled():
                    raise RuntimeError("Cancelled by user.")
                try:
                    client.command(stmt)
                    executed += 1
                except Exception as exc:
                    if continue_on_error:
                        errors += 1
                    else:
                        raise RuntimeError(f"Statement #{idx} failed: {exc}") from exc
                if on_progress and idx % 25 == 0:
                    on_progress(executed)
        finally:
            client.close()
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


