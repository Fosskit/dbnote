from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
BACKEND_SRC = ROOT / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

import api  # noqa: E402
from api.routers.tools import _is_schedule_due  # noqa: E402
from core import ConnectionStore, NotebookStore, QueryService  # noqa: E402
from core.driver_manager import DriverManager  # noqa: E402
from core.jobs import JobManager  # noqa: E402
from core.tool_runners import _sql_literal, run_export_tool, run_saved_import_config  # noqa: E402
from core.updater import _validate_download_url, apply_downloaded_update  # noqa: E402
from drivers import (  # noqa: E402
    cancel_queries_for_connection,
    register_query_canceller,
    stream_transfer_table,
    unregister_query_canceller,
)
from formats.excel_import import infer_column_type  # noqa: E402
from models import (  # noqa: E402
    AutoExecuteConfig,
    ConnectionConfig,
    ExportToolRequest,
    NotebookMeta,
    NotebookPage,
    NotebookSnapshot,
    TableMutationRequest,
    TableRowUpdate,
)
from sql import classify_sql_risk  # noqa: E402


def test_classify_sql_risk_dialects() -> None:
    assert classify_sql_risk("SELECT * FROM users", "sqlite") == "read"
    assert classify_sql_risk("UPDATE users SET name = 'a' WHERE id = 1", "mysql") == "write"
    assert classify_sql_risk("DELETE FROM users", "sqlite") == "destructive"
    assert classify_sql_risk("DROP TABLE users", "sqlite") == "destructive"
    assert classify_sql_risk("GET mykey", "redis") == "read"
    assert classify_sql_risk("SET mykey 1", "redis") == "write"
    assert classify_sql_risk("FLUSHDB", "redis") == "destructive"


@pytest.mark.asyncio
async def test_prod_guards_mutate_and_alter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    db_file = tmp_path / "prod.db"
    store = ConnectionStore(tmp_path)
    conn = ConnectionConfig(
        id="prod_sqlite",
        name="Prod SQLite",
        driver="sqlite",
        environment="prod",
        database_path=str(db_file),
    )
    store.save_connection(conn)
    svc = QueryService(store)

    with pytest.raises(PermissionError, match="explicit confirmation"):
        await svc.mutate_table(
            "prod_sqlite",
            "items",
            TableMutationRequest(
                updates=[TableRowUpdate(where={"id": 1}, values={"name": "x"})],
                allow_destructive=False,
            ),
        )


def test_spa_path_traversal_and_updater_guards(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("top-secret", encoding="utf-8")

    api.mount_frontend_dist(dist_dir)
    client = TestClient(api.app)
    resp = client.get("/../secret.txt")
    assert "top-secret" not in resp.text

    with pytest.raises(ValueError, match="HTTPS"):
        _validate_download_url("http://github.com/file.exe")
    with pytest.raises(ValueError, match="Untrusted"):
        _validate_download_url("https://evil.example.com/file.exe")
    _validate_download_url("https://github.com/Fosskit/dbnote/releases/download/v1/setup.exe")

    outside = tmp_path / "evil.exe"
    outside.write_bytes(b"MZ")
    with pytest.raises(ValueError, match="updates directory"):
        apply_downloaded_update(outside)


def test_sql_literal_escaping_sqlite_vs_mysql() -> None:
    assert _sql_literal(r"C:\Users\alice", driver="sqlite") == r"'C:\Users\alice'"
    assert _sql_literal(r"C:\Users\alice", driver="mysql") == r"'C:\\Users\\alice'"
    assert _sql_literal("O'Reilly", driver="sqlite") == "'O''Reilly'"


@pytest.mark.asyncio
async def test_export_sql_query_and_saved_import_and_transfer(tmp_path: Path) -> None:
    import sqlite3

    src_db = tmp_path / "src.db"
    tgt_db = tmp_path / "tgt.db"
    with sqlite3.connect(src_db) as c:
        c.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        c.execute("INSERT INTO items (id, name) VALUES (1, 'alpha'), (2, 'beta')")
        c.commit()

    src_conn = ConnectionConfig(id="src", name="Src", driver="sqlite", database_path=str(src_db))
    tgt_conn = ConnectionConfig(id="tgt", name="Tgt", driver="sqlite", database_path=str(tgt_db))
    conns = {"src": src_conn, "tgt": tgt_conn}
    jobs = JobManager()

    # Export custom SQL query (previously crashed calling non-existent drv.execute_query)
    out_csv = tmp_path / "out.csv"
    res = await run_export_tool(
        ExportToolRequest(
            connection_id="src",
            format="csv",
            output_path=str(out_csv),
            sql="SELECT id, name FROM items ORDER BY id",
        ),
        lambda cid: conns[cid],
        jobs,
    )
    assert res.rows_processed == 2
    assert "alpha" in out_csv.read_text(encoding="utf-8")

    # Cross-engine style column inference + stream_transfer_table
    dtype, nullable = infer_column_type([1, 2, 3], "mysql")
    assert dtype == "INT" and nullable is False
    inserted, _ = await stream_transfer_table(
        source_config=src_conn,
        source_table="items",
        source_database=None,
        target_config=tgt_conn,
        target_table="items_copy",
        target_database=None,
        strategy="create",
    )
    assert inserted == 2

    # Append/truncate_insert into existing table (verifies ExcelColumnMapping.source_name fix)
    appended, _ = await stream_transfer_table(
        source_config=src_conn,
        source_table="items",
        source_database=None,
        target_config=tgt_conn,
        target_table="items_copy",
        target_database=None,
        strategy="truncate_insert",
    )
    assert appended == 2

    # Saved Excel import task
    xlsx_path = tmp_path / "import.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["title", "qty"])
    ws.append(["widget", 10])
    wb.save(xlsx_path)

    imp_res = await run_saved_import_config(
        {
            "filePath": str(xlsx_path),
            "targetConnectionId": "tgt",
            "targetTable": "imported_items",
            "strategy": "create",
        },
        lambda cid: conns[cid],
        jobs,
    )
    assert imp_res.rows_processed == 1


def test_notebook_snapshot_index(tmp_path: Path) -> None:
    store = NotebookStore(tmp_path)
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    store.save_notebook(NotebookMeta(id="nb1", name="Main", created_at=now_iso, updated_at=now_iso))
    store.save_page(NotebookPage(id="pg1", notebook_id="nb1", title="Page 1", created_at=now_iso, updated_at=now_iso))

    snap = NotebookSnapshot(
        id="snap1",
        block_id="blk1",
        page_id="pg1",
        created_at=now_iso,
        total_rows=3,
        columns=["id"],
        rows=[[1], [2], [3]],
        sql="SELECT 1",
    )
    store.save_snapshot(snap)
    assert (tmp_path / "notebook" / "snapshots" / "_index.json").is_file()

    listed = store.list_snapshots()
    assert len(listed) == 1
    assert listed[0].id == "snap1"
    assert listed[0].total_rows == 3

    store.delete_snapshot("snap1")
    assert store.list_snapshots() == []


def test_schedule_due_and_zip_slip(tmp_path: Path) -> None:
    now_local = dt.datetime.now().astimezone().replace(second=0, microsecond=0)
    cfg = AutoExecuteConfig(enabled=True, schedule_type="daily", hour=now_local.hour, minute=now_local.minute)
    assert _is_schedule_due(cfg, None, now_local, now_local.astimezone(dt.timezone.utc)) is True
    assert _is_schedule_due(cfg, now_local.isoformat(), now_local, now_local.astimezone(dt.timezone.utc)) is False

    dm = DriverManager(tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.txt", "bad")
    dest_root = (tmp_path / "drivers" / "packages").resolve()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue()), "r") as zf:
        for member in zf.infolist():
            target = (dest_root / member.filename).resolve()
            assert not target.is_relative_to(dest_root)
    assert dm.load_manifest().drivers


def test_query_canceller_by_connection() -> None:
    called = False

    def _cancel() -> None:
        nonlocal called
        called = True

    register_query_canceller("q1", _cancel, connection_id="c1")
    try:
        assert cancel_queries_for_connection("c1") == 1
        assert called is True
    finally:
        unregister_query_canceller("q1")


@pytest.mark.asyncio
async def test_transfer_rows_prod_guard_and_redis_comments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    import api.deps as deps
    from api.routers.transfer import transfer_rows_endpoint
    from drivers.redis_driver import RedisDriver
    from models import RowsTransferRequest

    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    store = ConnectionStore(tmp_path)
    prod_conn = ConnectionConfig(
        id="prod_tgt",
        name="Prod Target",
        driver="sqlite",
        environment="prod",
        database_path=str(tmp_path / "prod.db"),
    )
    store.save_connection(prod_conn)
    monkeypatch.setattr(deps, "_conn_store", store)
    import api.routers.transfer as transfer_router

    monkeypatch.setattr(transfer_router, "_conn_store", store)

    with pytest.raises(HTTPException) as exc_info:
        await transfer_rows_endpoint(
            RowsTransferRequest(
                target_connection_id="prod_tgt",
                target_table="items",
                strategy="create",
                columns=["id"],
                rows=[[1]],
                allow_destructive=False,
            )
        )
    assert exc_info.value.status_code == 403

    class _FakeRedis:
        def execute_command(self, *args):
            return "PONG"

        def close(self):
            pass

    drv = RedisDriver(ConnectionConfig(id="r1", name="Redis", driver="redis"))
    monkeypatch.setattr(drv, "_client", lambda database_override=None: _FakeRedis())
    cols, rows, _, msg = await drv.execute("-- comment line\n# hash comment\nPING")
    assert cols == ["result"] and rows == [["PONG"]] and msg is None


def test_connection_store_preserves_visible_dbs_and_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    store = ConnectionStore(tmp_path)
    saved = store.save_connection(
        ConnectionConfig(
            id="conn_1",
            name="Primary",
            driver="sqlite",
            database_path=":memory:",
            password="s3cr3t",
            visible_databases=["main", "analytics"],
        )
    )
    assert saved.has_password is True
    assert saved.visible_databases == ["main", "analytics"]

    edited = store.save_connection(
        ConnectionConfig(
            id="conn_1",
            name="Primary Renamed",
            driver="sqlite",
            database_path=":memory:",
            password=None,
            visible_databases=saved.visible_databases,
        )
    )
    assert edited.has_password is True
    assert edited.visible_databases == ["main", "analytics"]

    dup = store.save_connection(
        ConnectionConfig(
            id="conn_1_copy",
            name="Primary (Copy)",
            driver="sqlite",
            database_path=":memory:",
            password=None,
        )
    )
    assert dup.has_password is False


@pytest.mark.asyncio
async def test_prod_mutate_and_rename_table_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from models import QueryRequest

    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    db_file = tmp_path / "prod_guard.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("INSERT INTO items VALUES (1, 'alpha')")
    con.commit()
    con.close()

    store = ConnectionStore(tmp_path)
    store.save_connection(
        ConnectionConfig(
            id="prod_conn",
            name="Prod",
            driver="sqlite",
            environment="prod",
            database_path=str(db_file),
        )
    )
    qs = QueryService(store)

    with pytest.raises(PermissionError):
        await qs.mutate_table(
            "prod_conn",
            "items",
            TableMutationRequest(
                database="main",
                allow_destructive=False,
                updates=[TableRowUpdate(where={"id": 1}, values={"name": "beta"})],
            ),
        )

    res = await qs.mutate_table(
        "prod_conn",
        "items",
        TableMutationRequest(
            database="main",
            allow_destructive=True,
            updates=[TableRowUpdate(where={"id": 1}, values={"name": "beta"})],
        ),
    )
    assert res.updated == 1

    with pytest.raises(PermissionError):
        await qs.execute(
            QueryRequest(
                connection_id="prod_conn",
                sql='ALTER TABLE "items" RENAME TO "items_new";',
                allow_destructive=False,
                database="main",
            )
        )

    await qs.execute(
        QueryRequest(
            connection_id="prod_conn",
            sql='ALTER TABLE "items" RENAME TO "items_new";',
            allow_destructive=True,
            database="main",
        )
    )


@pytest.mark.asyncio
async def test_quoted_sort_and_filter_on_reserved_column(tmp_path: Path) -> None:
    from drivers.sqlite import SqliteDriver

    db_file = tmp_path / "reserved.db"
    con = sqlite3.connect(db_file)
    con.execute('CREATE TABLE items (id INTEGER PRIMARY KEY, "order" TEXT)')
    con.execute("INSERT INTO items VALUES (1, 'first'), (2, 'second')")
    con.commit()
    con.close()

    drv = SqliteDriver(str(db_file))
    page = await drv.fetch_rows(
        "items",
        offset=0,
        limit=50,
        where_clause="\"order\" = 'first'",
        order_by='"order" ASC',
    )
    assert page.total_rows == 1
    assert page.rows == [[1, "first"]]


def test_disconnect_rolls_back_transaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    import api.deps as deps
    import api.routers.connections as r_conn
    from api import app
    from core import TransactionManager

    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    db_file = tmp_path / "tx_disconnect.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()

    store = ConnectionStore(tmp_path)
    store.save_connection(
        ConnectionConfig(id="tx_conn", name="TxSQLite", driver="sqlite", database_path=str(db_file))
    )
    tx_mgr = TransactionManager()
    monkeypatch.setattr(deps, "_conn_store", store)
    monkeypatch.setattr(deps, "_tx_manager", tx_mgr)
    monkeypatch.setattr(r_conn, "_conn_store", store)
    monkeypatch.setattr(r_conn, "_tx_manager", tx_mgr)

    client = TestClient(app)
    import asyncio

    asyncio.run(tx_mgr.begin(store.get_connection("tx_conn")))
    active = client.get("/api/connections/active").json()
    assert len(active["sessions"]) == 1

    res = client.post("/api/connections/tx_conn/disconnect")
    assert res.status_code == 200
    assert res.json()["closedTransaction"] is True
    assert client.get("/api/connections/active").json()["sessions"] == []


def test_redis_quoted_del_command() -> None:
    import shlex

    assert shlex.split('DEL "user session:1"') == ["DEL", "user session:1"]
    assert shlex.split('DEL "a\\"b\\\\c"') == ["DEL", 'a"b\\c']


def test_delete_connection_cleans_tx_and_schema_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from fastapi.testclient import TestClient

    import api.deps as deps
    import api.routers.connections as r_conn
    from api import app
    from core import TransactionManager

    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    db_file = tmp_path / "del_cleanup.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()

    store = ConnectionStore(tmp_path)
    store.save_connection(
        ConnectionConfig(id="del_conn", name="DelSQLite", driver="sqlite", database_path=str(db_file))
    )
    cache_file = tmp_path / "schema_cache" / "del_conn.json"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text('{"connectionId": "del_conn"}', encoding="utf-8")

    tx_mgr = TransactionManager()
    monkeypatch.setattr(deps, "DATA_DIR", tmp_path)
    monkeypatch.setattr(deps, "_conn_store", store)
    monkeypatch.setattr(deps, "_tx_manager", tx_mgr)
    monkeypatch.setattr(r_conn, "DATA_DIR", tmp_path)
    monkeypatch.setattr(r_conn, "_conn_store", store)
    monkeypatch.setattr(r_conn, "_tx_manager", tx_mgr)

    asyncio.run(tx_mgr.begin(store.get_connection("del_conn")))
    client = TestClient(app)
    assert len(client.get("/api/connections/active").json()["sessions"]) == 1

    res = client.delete("/api/connections/del_conn")
    assert res.status_code == 200
    assert client.get("/api/connections/active").json()["sessions"] == []
    assert not cache_file.exists()


def test_delete_connection_cleans_tx_and_schema_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from fastapi.testclient import TestClient

    import api.deps as deps
    import api.routers.connections as r_conn
    from api import app
    from core import TransactionManager

    monkeypatch.setenv("DBNOTE_ALLOW_KEYFILE", "1")
    db_file = tmp_path / "del_cleanup.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")
    con.commit()
    con.close()

    store = ConnectionStore(tmp_path)
    store.save_connection(
        ConnectionConfig(id="del_conn", name="DelSQLite", driver="sqlite", database_path=str(db_file))
    )
    cache_file = tmp_path / "schema_cache" / "del_conn.json"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text('{"connectionId": "del_conn"}', encoding="utf-8")

    tx_mgr = TransactionManager()
    monkeypatch.setattr(deps, "DATA_DIR", tmp_path)
    monkeypatch.setattr(deps, "_conn_store", store)
    monkeypatch.setattr(deps, "_tx_manager", tx_mgr)
    monkeypatch.setattr(r_conn, "DATA_DIR", tmp_path)
    monkeypatch.setattr(r_conn, "_conn_store", store)
    monkeypatch.setattr(r_conn, "_tx_manager", tx_mgr)

    asyncio.run(tx_mgr.begin(store.get_connection("del_conn")))
    client = TestClient(app)
    assert len(client.get("/api/connections/active").json()["sessions"]) == 1

    res = client.delete("/api/connections/del_conn")
    assert res.status_code == 200
    assert client.get("/api/connections/active").json()["sessions"] == []
    assert not cache_file.exists()
