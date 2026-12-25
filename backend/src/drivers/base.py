from __future__ import annotations

import asyncio
import datetime as dt
import re
import threading
import time
import uuid
from typing import Any, Awaitable, Callable, Protocol, TypeVar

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



def open_driver(config: ConnectionConfig) -> DatabaseDriver:
    from drivers.clickhouse import ClickHouseDriver
    from drivers.mariadb import MariaDbDriver
    from drivers.redis_driver import RedisDriver
    from drivers.sqlite import SqliteDriver

    if config.driver == "sqlite":
        return SqliteDriver(config.database_path or ":memory:", connection_id=config.id)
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
                                data_type, _ = infer_column_type(sample, target_config.driver)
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
                        eff_maps = [ExcelColumnMapping(source_index=i, source_name=c, target_column=c) for i, c in enumerate(cols)]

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
