from __future__ import annotations

import asyncio
import shlex
import time
from typing import Any

from drivers.base import DriverNotInstalledError
from models import (
    ConnectionConfig,
    TableColumnInfo,
    TableMutationRequest,
    TableMutationResult,
    TableRowsPage,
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
                if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("--")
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
            collected: list[str] = []
            cursor = 0
            while True:
                cursor, keys = client.scan(cursor=cursor, count=200)
                collected.extend(str(k) for k in keys)
                if cursor == 0 or len(collected) >= 200:
                    break
            return collected[:200]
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


