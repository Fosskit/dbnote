from __future__ import annotations

import asyncio
import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Any

import aiosqlite

from drivers.ssh_tunnel import maybe_ssh_tunnel
from models import ConnectionConfig, TransactionStatus


@dataclass
class _ActiveSession:
    driver: str
    conn: Any
    connection_name: str = ""
    host: str | None = None
    database: str | None = None
    tunnel_ctx: Any = None
    pending_statements: int = 0
    started_at: str = field(default_factory=lambda: dt.datetime.now(dt.timezone.utc).isoformat())
    started_perf: float = field(default_factory=time.perf_counter)


class TransactionManager:
    """Manages manual transaction sessions for SQLite and MariaDB/MySQL connections."""

    def __init__(self) -> None:
        self._sessions: dict[str, _ActiveSession] = {}

    def list_sessions(self) -> list[dict[str, Any]]:
        now = time.perf_counter()
        return [
            {
                "session_id": f"tx-{cid}",
                "connection_id": cid,
                "connection_name": sess.connection_name or cid,
                "driver": sess.driver,
                "host": sess.host,
                "database": sess.database,
                "kind": "transaction",
                "status": "in_transaction",
                "started_at": sess.started_at,
                "duration_ms": int((now - sess.started_perf) * 1000),
                "pending_statements": sess.pending_statements,
            }
            for cid, sess in self._sessions.items()
        ]

    def status(self, connection_id: str) -> TransactionStatus:
        sess = self._sessions.get(connection_id)
        return TransactionStatus(
            connection_id=connection_id,
            mode="manual" if sess else "auto",
            in_transaction=sess is not None,
            pending_statements=sess.pending_statements if sess else 0,
        )

    async def begin(self, config: ConnectionConfig) -> TransactionStatus:
        if config.id in self._sessions:
            return self.status(config.id)

        if config.driver == "sqlite":
            conn = await aiosqlite.connect(config.database_path or ":memory:")
            await conn.execute("BEGIN")
            self._sessions[config.id] = _ActiveSession(
                driver="sqlite",
                conn=conn,
                connection_name=config.name,
                host=config.database_path,
                database="main",
            )
            return self.status(config.id)

        if config.driver in ("mariadb", "mysql"):
            import pymysql

            tunnel_ctx = maybe_ssh_tunnel(config)
            eff = await tunnel_ctx.__aenter__()
            try:
                ssl_cfg = {"check_hostname": eff.ssl_verify} if eff.ssl else None

                def _open():
                    c = pymysql.connect(
                        host=eff.host or "127.0.0.1",
                        port=eff.port or 3306,
                        user=eff.username or "root",
                        password=eff.password or "",
                        database=eff.database or None,
                        ssl=ssl_cfg,
                        connect_timeout=10,
                        autocommit=False,
                    )
                    c.begin()
                    return c

                conn = await asyncio.to_thread(_open)
            except Exception:
                await tunnel_ctx.__aexit__(None, None, None)
                raise
            self._sessions[config.id] = _ActiveSession(
                driver=config.driver,
                conn=conn,
                connection_name=config.name,
                host=config.host,
                database=config.database,
                tunnel_ctx=tunnel_ctx,
            )
            return self.status(config.id)

        raise NotImplementedError(f"Manual transactions are not supported for '{config.driver}'")

    async def execute_in_tx(
        self, connection_id: str, sql: str
    ) -> tuple[list[str], list[list[Any]], int, str | None]:
        sess = self._sessions.get(connection_id)
        if not sess:
            raise RuntimeError("No active manual transaction for this connection")

        started = time.perf_counter()
        if sess.driver == "sqlite":
            cursor = await sess.conn.execute(sql)
            sess.pending_statements += 1
            if cursor.description is not None:
                columns = [d[0] for d in cursor.description]
                rows = [list(r) for r in await cursor.fetchall()]
                return columns, rows, int((time.perf_counter() - started) * 1000), None
            return [], [], int((time.perf_counter() - started) * 1000), f"Staged in transaction (rows: {cursor.rowcount})"

        def _exec_mysql():
            with sess.conn.cursor() as cursor:
                cursor.execute(sql)
                if cursor.description:
                    columns = [d[0] for d in cursor.description]
                    rows = [list(r) for r in cursor.fetchall()]
                    return columns, rows, None
                return [], [], f"Staged in transaction (rows: {cursor.rowcount})"

        columns, rows, msg = await asyncio.to_thread(_exec_mysql)
        sess.pending_statements += 1
        return columns, rows, int((time.perf_counter() - started) * 1000), msg

    async def commit(self, connection_id: str) -> TransactionStatus:
        sess = self._sessions.pop(connection_id, None)
        if not sess:
            return self.status(connection_id)
        try:
            if sess.driver == "sqlite":
                await sess.conn.commit()
                await sess.conn.close()
            else:
                await asyncio.to_thread(sess.conn.commit)
                await asyncio.to_thread(sess.conn.close)
        finally:
            if sess.tunnel_ctx is not None:
                await sess.tunnel_ctx.__aexit__(None, None, None)
        return self.status(connection_id)

    async def rollback(self, connection_id: str) -> TransactionStatus:
        sess = self._sessions.pop(connection_id, None)
        if not sess:
            return self.status(connection_id)
        try:
            if sess.driver == "sqlite":
                await sess.conn.rollback()
                await sess.conn.close()
            else:
                await asyncio.to_thread(sess.conn.rollback)
                await asyncio.to_thread(sess.conn.close)
        finally:
            if sess.tunnel_ctx is not None:
                await sess.tunnel_ctx.__aexit__(None, None, None)
        return self.status(connection_id)
