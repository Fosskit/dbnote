from __future__ import annotations

import gzip
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

_BACKEND_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(_BACKEND_SRC))

from core.jobs import JobManager
from core.tool_runners import _iter_sql_statements, run_sql_import
from models import ConnectionConfig, SqlImportRequest


def test_iter_sql_statements_handles_quotes_comments_and_delimiter() -> None:
    sql_lines = [
        "-- comment ; ignored\n",
        "# hash comment ; ignored\n",
        "/* block ; comment */\n",
        "CREATE TABLE t (id INT, note TEXT);\n",
        "INSERT INTO t VALUES (1, 'a;b''c');\n",
        "DELIMITER $$\n",
        "CREATE TRIGGER tr AFTER INSERT ON t BEGIN INSERT INTO t VALUES (2, 'x;y'); END$$\n",
        "DELIMITER ;\n",
        "INSERT INTO t VALUES (3, 'done');\n",
    ]
    stmts = list(_iter_sql_statements(sql_lines))
    assert len(stmts) == 4
    assert stmts[0].startswith("/* block ; comment */")
    assert "CREATE TABLE t" in stmts[0]
    assert stmts[1] == "INSERT INTO t VALUES (1, 'a;b''c')"
    assert stmts[2].startswith("CREATE TRIGGER tr")
    assert stmts[3] == "INSERT INTO t VALUES (3, 'done')"


@pytest.mark.asyncio
async def test_run_sql_import_plain_gz_and_zip(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    conn = ConnectionConfig(
        id="sqlite-test",
        name="SQLite Test",
        driver="sqlite",
        environment="dev",
        database_path=str(db_path),
    )
    jm = JobManager()

    sql_file = tmp_path / "seed.sql"
    sql_file.write_text(
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);\n"
        "INSERT INTO items (id, name) VALUES (1, 'one;two');\n",
        encoding="utf-8",
    )
    res_plain = await run_sql_import(
        SqlImportRequest(connection_id=conn.id, file_path=str(sql_file), mode="realtime"),
        lambda _cid: conn,
        jm,
    )
    assert res_plain.rows_processed == 2

    gz_file = tmp_path / "more.sql.gz"
    with gzip.open(gz_file, "wt", encoding="utf-8") as fh:
        fh.write("INSERT INTO items (id, name) VALUES (2, 'from_gz');\n")
    res_gz = await run_sql_import(
        SqlImportRequest(connection_id=conn.id, file_path=str(gz_file), mode="realtime"),
        lambda _cid: conn,
        jm,
    )
    assert res_gz.rows_processed == 1

    zip_file = tmp_path / "bundle.zip"
    with zipfile.ZipFile(zip_file, "w") as zf:
        zf.writestr("01_bad_and_good.sql", "INSERT INTO missing_tbl VALUES (1);\nINSERT INTO items (id, name) VALUES (3, 'from_zip');\n")
    res_zip = await run_sql_import(
        SqlImportRequest(
            connection_id=conn.id,
            file_path=str(zip_file),
            continue_on_error=True,
            mode="realtime",
        ),
        lambda _cid: conn,
        jm,
    )
    assert res_zip.rows_processed == 1
    assert "1 error(s) skipped" in res_zip.message

    with sqlite3.connect(db_path) as raw:
        rows = raw.execute("SELECT id, name FROM items ORDER BY id").fetchall()
    assert rows == [(1, "one;two"), (2, "from_gz"), (3, "from_zip")]


@pytest.mark.asyncio
async def test_run_sql_import_persists_fk_off_across_statements(tmp_path: Path) -> None:
    db_path = tmp_path / "fk.db"
    conn = ConnectionConfig(
        id="sqlite-fk",
        name="SQLite FK",
        driver="sqlite",
        environment="dev",
        database_path=str(db_path),
    )
    jm = JobManager()

    # Child table & row created/inserted BEFORE parent table & row;
    # only succeeds if PRAGMA foreign_keys = OFF persists across statements in one session.
    sql_file = tmp_path / "fk_order.sql"
    sql_file.write_text(
        "CREATE TABLE invoice_details (id INTEGER PRIMARY KEY, invoice_id INTEGER REFERENCES invoices(id));\n"
        "INSERT INTO invoice_details (id, invoice_id) VALUES (1, 10);\n"
        "CREATE TABLE invoices (id INTEGER PRIMARY KEY, code TEXT);\n"
        "INSERT INTO invoices (id, code) VALUES (10, 'INV-10');\n",
        encoding="utf-8",
    )
    res = await run_sql_import(
        SqlImportRequest(
            connection_id=conn.id,
            file_path=str(sql_file),
            disable_foreign_keys=True,
            mode="realtime",
        ),
        lambda _cid: conn,
        jm,
    )
    assert res.rows_processed == 4
    with sqlite3.connect(db_path) as raw:
        assert raw.execute("SELECT id, invoice_id FROM invoice_details").fetchall() == [(1, 10)]


def test_iter_sql_statements_comments_and_trailing_block_comment() -> None:
    sql_lines = [
        "/*!40101 SET NAMES utf8mb4 */;\n",
        "SELECT 1#inline hash\n",
        "FROM t;\n",
        "SELECT 2-- inline dash\n",
        "FROM t;\n",
        "/* Dump completed on 2026-12-25 */\n",
    ]
    stmts = list(_iter_sql_statements(sql_lines))
    assert len(stmts) == 3
    assert stmts[0] == "/*!40101 SET NAMES utf8mb4 */"
    assert stmts[1] == "SELECT 1\nFROM t"
    assert stmts[2] == "SELECT 2\nFROM t"


def test_mariadb_execute_script_stream_batches_and_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from drivers.mariadb import MariaDbDriver

    executed_calls: list[str] = []
    state = {"commits": 0, "rollbacks": 0, "autocommit": None, "multi": None}

    class _FakeCursor:
        description = None

        def execute(self, sql: str) -> None:
            executed_calls.append(sql)
            if "FAIL_HERE" in sql:
                raise RuntimeError("boom")

        def fetchall(self):
            return []

        def nextset(self) -> bool:
            return False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def commit(self) -> None:
            state["commits"] += 1

        def rollback(self) -> None:
            state["rollbacks"] += 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    drv = MariaDbDriver(ConnectionConfig(id="m1", name="Maria", driver="mariadb"))

    def _fake_connect(database_override=None, *, autocommit=True, multi_statements=False):
        state["autocommit"] = autocommit
        state["multi"] = multi_statements
        return _FakeConn()

    monkeypatch.setattr(drv, "_connect", _fake_connect)

    stmts = [f"INSERT INTO t VALUES ({i})" for i in range(10)]
    executed, errors = drv._execute_script_stream_sync(stmts, disable_foreign_keys=True)
    assert executed == 10
    assert errors == 0
    assert state["autocommit"] is False
    assert state["multi"] is True
    assert state["commits"] >= 1
    assert "SET FOREIGN_KEY_CHECKS = 0" in executed_calls
    assert "SET UNIQUE_CHECKS = 0" in executed_calls
    assert "SET FOREIGN_KEY_CHECKS = 1" in executed_calls
    assert "SET UNIQUE_CHECKS = 1" in executed_calls
    # 10 INSERTs were batched into a single cursor.execute() call (+ 4 SET statements = 5 total)
    assert len(executed_calls) == 5

    executed_calls.clear()
    state["rollbacks"] = 0
    with pytest.raises(RuntimeError, match="Statement #1 failed"):
        drv._execute_script_stream_sync(["INSERT INTO t VALUES (1)", "FAIL_HERE"], disable_foreign_keys=True)
    assert state["rollbacks"] >= 1


@pytest.mark.asyncio
async def test_background_sql_import_reports_real_rows_and_task_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    import api.deps as deps
    import api.routers.tools as tools_router
    from core.tasks import TaskStore
    from models import SavedTaskCreate

    db_path = tmp_path / "bg.db"
    conn = ConnectionConfig(
        id="sqlite-bg",
        name="SQLite BG",
        driver="sqlite",
        environment="dev",
        database_path=str(db_path),
    )
    sql_file = tmp_path / "bg.sql"
    sql_file.write_text(
        "CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY);\n"
        "INSERT OR REPLACE INTO t VALUES (1);\n"
        "INSERT OR REPLACE INTO t VALUES (2);\n",
        encoding="utf-8",
    )

    jm = JobManager(data_dir=tmp_path)
    ts = TaskStore(tmp_path)
    monkeypatch.setattr(deps, "_job_manager", jm)
    monkeypatch.setattr(deps, "_task_store", ts)
    monkeypatch.setattr(tools_router, "_job_manager", jm)
    monkeypatch.setattr(tools_router, "_task_store", ts)
    monkeypatch.setattr(tools_router, "_require_conn", lambda _cid: conn)

    res = await tools_router.tool_sql_import(
        SqlImportRequest(connection_id=conn.id, file_path=str(sql_file), mode="background")
    )
    await asyncio.sleep(0.15)
    job = next(j for j in jm.list_jobs() if j.id == res.job_id)
    assert job.status == "completed"
    assert job.processed_rows == 3
    assert job.total_rows == 3

    saved = ts.create_task(
        SavedTaskCreate(
            name="Nightly SQL Import",
            kind="import",
            execution_mode="background",
            config={
                "importMode": "sql",
                "targetConnectionId": conn.id,
                "filePath": str(sql_file),
            },
        )
    )
    task_res = await tools_router.run_saved_task_endpoint(saved.id)
    await asyncio.sleep(0.15)
    task_job = next(j for j in jm.list_jobs() if j.id == task_res.job_id)
    assert task_job.kind == "sql_import"
    assert task_job.processed_rows == 3
