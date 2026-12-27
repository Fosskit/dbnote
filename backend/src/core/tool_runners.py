from __future__ import annotations

import asyncio
import base64
import csv
import datetime as dt
import gzip
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Callable

from core.jobs import JobManager
from core.tasks import TaskStore
from drivers import stream_transfer_table, with_driver
from formats.excel_import import preview_excel, read_excel_rows_for_import
from sql import classify_sql_risk
from models import (
    BackupDatabaseTarget,
    BackupToolRequest,
    ConnectionConfig,
    DumpToolRequest,
    ExcelColumnMapping,
    ExcelNewColumnSpec,
    ExportToolRequest,
    MultiTransferRequest,
    SavedTask,
    SqlImportRequest,
    TaskList,
    ToolRunResult,
)


def _quote_ident(name: str, driver: str) -> str:
    if driver == "mysql" or driver == "mariadb":
        return f"`{name.replace('`', '``')}`"
    return f'"{name.replace(chr(34), chr(34) * 2)}"'


def _sql_literal(val: Any, *, hex_blob: bool = True, driver: str = "mysql") -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (dt.datetime, dt.date)):
        return "'" + val.isoformat().replace("'", "''") + "'"
    if isinstance(val, (bytes, bytearray)):
        if hex_blob:
            return "0x" + bytes(val).hex()
        decoded = bytes(val).decode("utf-8", errors="replace")
        if driver in ("mysql", "mariadb"):
            decoded = decoded.replace("\\", "\\\\")
        return "'" + decoded.replace("'", "''") + "'"
    s = str(val)
    if driver in ("mysql", "mariadb"):
        s = s.replace("\\", "\\\\")
    s = s.replace("'", "''")
    return f"'{s}'"


def _build_insert_batches(
    table: str,
    columns: list[str],
    rows: list[list[Any]],
    driver: str,
    batch_size: int = 200,
    insert_mode: str = "extended",
    complete_inserts: bool = True,
    hex_blob: bool = True,
) -> list[str]:
    if not rows or not columns:
        return []
    qtbl = _quote_ident(table, driver)
    cols_clause = f" ({', '.join(_quote_ident(c, driver) for c in columns)})" if complete_inserts else ""
    if insert_mode == "replace":
        verb = "REPLACE INTO" if driver in ("mysql", "mariadb") else "INSERT OR REPLACE INTO"
    elif insert_mode == "insert_ignore":
        verb = "INSERT IGNORE INTO" if driver in ("mysql", "mariadb") else "INSERT OR IGNORE INTO"
    else:
        verb = "INSERT INTO"

    stmts: list[str] = []
    step = 1 if insert_mode == "single" else max(1, batch_size)
    for i in range(0, len(rows), step):
        chunk = rows[i : i + step]
        vals = ",\n  ".join(
            "(" + ", ".join(_sql_literal(v, hex_blob=hex_blob, driver=driver) for v in row) + ")" for row in chunk
        )
        stmts.append(f"{verb} {qtbl}{cols_clause} VALUES\n  {vals};")
    return stmts


def _write_csv(path: Path, columns: list[str], rows: list[list[Any]], include_headers: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        if include_headers and columns:
            writer.writerow(columns)
        for row in rows:
            writer.writerow(["" if v is None else v for v in row])


def _write_json(path: Path, columns: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records = []
    for row in rows:
        rec = {}
        for idx, col in enumerate(columns):
            val = row[idx] if idx < len(row) else None
            if isinstance(val, (dt.datetime, dt.date)):
                val = val.isoformat()
            elif isinstance(val, (bytes, bytearray)):
                val = val.hex()
            rec[col] = val
        records.append(rec)
    path.write_text(json.dumps(records, indent=2, default=str), encoding="utf-8")


async def run_multi_transfer(
    req: MultiTransferRequest,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    src_conn = get_conn(req.source_connection_id)
    tgt_conn = get_conn(req.target_connection_id)
    if tgt_conn.environment == "prod" and not req.allow_destructive:
        raise PermissionError(
            f"Target connection '{tgt_conn.name}' is Production. Confirm destructive/write execution first."
        )
    if not req.tables:
        raise ValueError("Select at least one table to transfer.")

    owns_job = job_id is None
    if job_id is None:
        job = job_manager.create_job(
            "transfer",
            f"Transfer {len(req.tables)} table(s) -> {tgt_conn.name}",
            total_rows=len(req.tables),
            detail="Starting multi-table transfer...",
            task_kind="transfer",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
        job_id = job.id

    total_inserted = 0
    details: list[str] = []
    try:
        for idx, tbl in enumerate(req.tables, start=1):
            if job_manager.is_cancelled(job_id):
                raise RuntimeError("Transfer cancelled.")
            target_name = f"{req.table_prefix}{tbl}" if req.table_prefix else tbl
            job_manager.update_job(
                job_id,
                processed_rows=idx - 1,
                total_rows=len(req.tables),
                detail=f"[{idx}/{len(req.tables)}] Streaming {tbl} -> {target_name}...",
            )
            inserted, _ddl = await stream_transfer_table(
                source_config=src_conn,
                source_table=tbl,
                source_database=req.source_database,
                target_config=tgt_conn,
                target_table=target_name,
                target_database=req.target_database,
                strategy=req.strategy,
                auto_id_pk=False,
                batch_size=req.batch_size,
                clone_source_ddl=True,
                disable_foreign_keys=req.disable_foreign_keys,
                disable_unique_checks=req.disable_unique_checks,
                insert_ignore=req.insert_ignore,
                on_progress=lambda p, total, msg, i=idx, tn=tbl: job_manager.update_job(
                    job_id,
                    detail=f"[{i}/{len(req.tables)}] {tn}: {msg}",
                ),
                is_cancelled=lambda: job_manager.is_cancelled(job_id),
            )
            total_inserted += inserted
            details.append(f"{tbl} -> {target_name}: {inserted:,} rows")
            job_manager.update_job(
                job_id,
                processed_rows=idx,
                total_rows=len(req.tables),
                detail=f"[{idx}/{len(req.tables)}] {tbl} -> {target_name} ({inserted:,} rows)",
            )

        msg = f"Transferred {len(req.tables)} table(s), {total_inserted:,} total rows"
        if owns_job:
            job_manager.complete_job(job_id, detail=msg, processed_rows=len(req.tables))
        return ToolRunResult(job_id=job_id, status="completed", message=msg, rows_processed=total_inserted, details=details)
    except Exception as exc:
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise


async def run_export_tool(
    req: ExportToolRequest,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    conn = get_conn(req.connection_id)
    eff_conn = conn.model_copy(update={"database": req.database}) if req.database else conn
    out_path = Path(req.output_path)
    owns_job = job_id is None

    if job_id is None:
        job = job_manager.create_job(
            "export",
            f"Export ({req.format.upper()}) -> {out_path.name}",
            total_rows=max(1, len(req.tables)),
            detail="Preparing export...",
            task_kind="export",
            task_config=req.model_dump(mode="json", by_alias=True),
        )
        job_id = job.id

    total_rows = 0
    details: list[str] = []
    try:
        if req.sql and req.sql.strip():
            risk = classify_sql_risk(req.sql, conn.driver)
            if conn.read_only and risk != "read":
                raise PermissionError("Connection is read-only; write/destructive SQL is blocked.")
            if conn.environment == "prod" and risk == "destructive":
                raise PermissionError("Destructive SQL on prod connection cannot be exported directly.")
            cols, rows, _, _ = await with_driver(
                eff_conn,
                lambda drv: drv.execute(req.sql or ""),
                operation="export_query",
            )
            total_rows = len(rows)
            if req.format == "csv":
                _write_csv(out_path, cols, rows, req.include_headers)
            elif req.format == "json":
                _write_json(out_path, cols, rows)
            elif req.format == "sql":
                out_path.parent.mkdir(parents=True, exist_ok=True)
                stmts = _build_insert_batches("query_result", cols, rows, conn.driver)
                out_path.write_text("\n\n".join(stmts), encoding="utf-8")
            else:
                _write_xlsx_sheets(out_path, [("query_result", cols, rows)])
            details.append(f"Query result: {total_rows:,} rows -> {out_path}")
        else:
            if not req.tables:
                raise ValueError("Select at least one table or provide a SQL query to export.")
            sheets: list[tuple[str, list[str], list[list[Any]]]] = []
            sql_chunks: list[str] = []
            for idx, tbl in enumerate(req.tables, start=1):
                if job_manager.is_cancelled(job_id):
                    raise RuntimeError("Export cancelled.")
                job_manager.update_job(
                    job_id,
                    processed_rows=idx - 1,
                    total_rows=len(req.tables),
                    detail=f"[{idx}/{len(req.tables)}] Exporting {tbl}...",
                )
                cols, rows = await with_driver(
                    eff_conn,
                    lambda drv, t=tbl: drv.fetch_all_rows_for_transfer(t, req.database),
                    operation="export_read",
                )
                total_rows += len(rows)
                if req.format == "xlsx":
                    sheets.append((tbl[:31], cols, rows))
                elif req.format == "sql":
                    sql_chunks.extend(_build_insert_batches(tbl, cols, rows, conn.driver))
                elif len(req.tables) == 1:
                    if req.format == "csv":
                        _write_csv(out_path, cols, rows, req.include_headers)
                    else:
                        _write_json(out_path, cols, rows)
                else:
                    target_dir = out_path if out_path.suffix == "" else out_path.parent / out_path.stem
                    file_path = target_dir / f"{tbl}.{req.format}"
                    if req.format == "csv":
                        _write_csv(file_path, cols, rows, req.include_headers)
                    else:
                        _write_json(file_path, cols, rows)
                details.append(f"{tbl}: {len(rows):,} rows")
                job_manager.update_job(job_id, processed_rows=idx, total_rows=len(req.tables))

            if req.format == "xlsx":
                _write_xlsx_sheets(out_path, sheets)
            elif req.format == "sql":
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text("\n\n".join(sql_chunks), encoding="utf-8")

        msg = f"Exported {total_rows:,} rows to {out_path}"
        if owns_job:
            job_manager.complete_job(job_id, detail=msg, processed_rows=max(1, len(req.tables)))
        return ToolRunResult(
            job_id=job_id,
            status="completed",
            message=msg,
            output_path=str(out_path),
            rows_processed=total_rows,
            details=details,
        )
    except Exception as exc:
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise


def _write_xlsx_sheets(path: Path, sheets: list[tuple[str, list[str], list[list[Any]]]]) -> None:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise RuntimeError("openpyxl is required for XLSX export. Install it or choose CSV/JSON/SQL.") from exc
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook(write_only=True)
    for name, cols, rows in sheets:
        ws = wb.create_sheet(title=name or "Sheet1")
        if cols:
            ws.append(cols)
        for row in rows:
            ws.append([v.isoformat() if isinstance(v, (dt.datetime, dt.date)) else v for v in row])
    wb.save(path)


def _apply_timestamp(path: Path, add_timestamp: bool) -> Path:
    if not add_timestamp:
        return path
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    if path.suffix.lower() in (".sql", ".zip", ".gz"):
        return path.with_name(f"{path.stem}_{stamp}{path.suffix}")
    return path.with_name(f"{path.name}_{stamp}")


async def _collect_database_sql(
    *,
    conn: ConnectionConfig,
    db_name: str | None,
    tables: list[str],
    include_create_database: bool,
    include_schema: bool,
    include_data: bool,
    drop_before_create: bool,
    if_not_exists: bool,
    include_triggers: bool,
    include_views: bool,
    include_routines: bool,
    include_events: bool,
    disable_foreign_keys: bool,
    single_transaction: bool,
    lock_tables: bool,
    insert_mode: str,
    insert_batch_size: int,
    complete_inserts: bool,
    hex_blob: bool,
    job_manager: JobManager,
    job_id: str,
    progress_offset: int,
    total_units: int,
) -> tuple[str, int, list[str]]:
    eff_conn = conn.model_copy(update={"database": db_name}) if db_name else conn
    is_mysql = conn.driver in ("mysql", "mariadb")
    lines: list[str] = [
        f"-- Database: {db_name or 'default'} ({conn.driver})",
        f"-- Generated: {dt.datetime.now(dt.timezone.utc).isoformat()}",
    ]
    if is_mysql and disable_foreign_keys:
        lines.append("SET FOREIGN_KEY_CHECKS = 0;")
    if is_mysql and single_transaction:
        lines.append("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ;")
        lines.append("START TRANSACTION;")
    if include_create_database and db_name and is_mysql:
        qdb = _quote_ident(db_name, conn.driver)
        lines.append(f"CREATE DATABASE IF NOT EXISTS {qdb};")
        lines.append(f"USE {qdb};")
    lines.append("")

    total_rows = 0
    details: list[str] = []

    for idx, tbl in enumerate(tables, start=1):
        if job_manager.is_cancelled(job_id):
            raise RuntimeError("Operation cancelled.")
        cur_unit = progress_offset + idx - 1
        job_manager.update_job(
            job_id,
            processed_rows=cur_unit,
            total_rows=max(1, total_units),
            detail=f"[{db_name or 'default'}] {tbl} ({idx}/{len(tables)})...",
        )
        lines.append(f"-- Table: {tbl}")
        if drop_before_create:
            lines.append(f"DROP TABLE IF EXISTS {_quote_ident(tbl, conn.driver)};")
        if include_schema:
            td = await with_driver(
                eff_conn,
                lambda drv, t=tbl: drv.get_table_details(t, db_name),
                operation="backup_schema",
            )
            if td.ddl:
                ddl = td.ddl.rstrip(";") + ";"
                if if_not_exists:
                    ddl = re.sub(r"^(\s*CREATE\s+TABLE\s+)(?!IF\s+NOT\s+EXISTS)", r"\1IF NOT EXISTS ", ddl, count=1, flags=re.I)
                lines.append(ddl)
            if include_triggers and td.triggers:
                for trig in td.triggers:
                    if trig.statement:
                        lines.append(f"-- Trigger: {trig.name}")
                        lines.append(trig.statement.rstrip(";") + ";")
        if include_data:
            if is_mysql and lock_tables:
                lines.append(f"LOCK TABLES {_quote_ident(tbl, conn.driver)} WRITE;")
            tbl_rows = 0

            async def _read_batches(drv: Any) -> None:
                nonlocal tbl_rows
                async for _tr, cols, batch in drv.stream_table_batches(tbl, db_name, batch_size=insert_batch_size):
                    if job_manager.is_cancelled(job_id):
                        raise RuntimeError("Operation cancelled.")
                    if batch:
                        tbl_rows += len(batch)
                        lines.extend(
                            _build_insert_batches(
                                tbl,
                                cols,
                                batch,
                                conn.driver,
                                batch_size=insert_batch_size,
                                insert_mode=insert_mode,
                                complete_inserts=complete_inserts,
                                hex_blob=hex_blob,
                            )
                        )

            await with_driver(eff_conn, _read_batches, operation="backup_data")
            total_rows += tbl_rows
            if is_mysql and lock_tables:
                lines.append("UNLOCK TABLES;")
            details.append(f"{db_name + '.' if db_name else ''}{tbl}: {tbl_rows:,} rows")
        else:
            details.append(f"{db_name + '.' if db_name else ''}{tbl}: schema only")
        lines.append("")

    if is_mysql and (include_views or include_routines or include_events):
        async def _extra_objects(drv: Any) -> None:
            if include_views:
                try:
                    _, vrows, _, _ = await drv.execute(
                        f"SHOW FULL TABLES FROM {_quote_ident(db_name, conn.driver)} WHERE Table_type = 'VIEW'"
                        if db_name
                        else "SHOW FULL TABLES WHERE Table_type = 'VIEW'"
                    )
                    for vr in vrows:
                        vname = str(vr[0])
                        _, cv, _, _ = await drv.execute(f"SHOW CREATE VIEW {_quote_ident(vname, conn.driver)}")
                        if cv and len(cv[0]) > 1:
                            lines.append(f"-- View: {vname}")
                            lines.append(f"DROP VIEW IF EXISTS {_quote_ident(vname, conn.driver)};")
                            lines.append(str(cv[0][1]).rstrip(";") + ";\n")
                except Exception:
                    pass
            if include_routines and db_name:
                for rtype in ("PROCEDURE", "FUNCTION"):
                    try:
                        _, rrows, _, _ = await drv.execute(f"SHOW {rtype} STATUS WHERE Db = '{db_name.replace(chr(39), '')}'")
                        for rr in rrows:
                            rname = str(rr[1])
                            _, cr, _, _ = await drv.execute(f"SHOW CREATE {rtype} {_quote_ident(rname, conn.driver)}")
                            if cr and len(cr[0]) > 2 and cr[0][2]:
                                lines.append(f"-- {rtype}: {rname}")
                                lines.append(f"DROP {rtype} IF EXISTS {_quote_ident(rname, conn.driver)};")
                                lines.append(str(cr[0][2]).rstrip(";") + ";\n")
                    except Exception:
                        pass
            if include_events and db_name:
                try:
                    _, erows, _, _ = await drv.execute(f"SHOW EVENTS FROM {_quote_ident(db_name, conn.driver)}")
                    for er in erows:
                        ename = str(er[1])
                        _, ce, _, _ = await drv.execute(f"SHOW CREATE EVENT {_quote_ident(ename, conn.driver)}")
                        if ce and len(ce[0]) > 3 and ce[0][3]:
                            lines.append(f"-- Event: {ename}")
                            lines.append(f"DROP EVENT IF EXISTS {_quote_ident(ename, conn.driver)};")
                            lines.append(str(ce[0][3]).rstrip(";") + ";\n")
                except Exception:
                    pass

        await with_driver(eff_conn, _extra_objects, operation="backup_objects")

    if is_mysql and single_transaction:
        lines.append("COMMIT;")
    if is_mysql and disable_foreign_keys:
        lines.append("SET FOREIGN_KEY_CHECKS = 1;")
    return "\n".join(lines), total_rows, details


async def _execute_backup_or_dump(
    *,
    kind: str,
    conn: ConnectionConfig,
    db_targets: list[BackupDatabaseTarget],
    output_path: str,
    output_mode: str,
    compression: str,
    add_timestamp: bool,
    include_create_database: bool,
    include_schema: bool,
    include_data: bool,
    drop_before_create: bool,
    if_not_exists: bool,
    include_triggers: bool,
    include_views: bool,
    include_routines: bool,
    include_events: bool,
    disable_foreign_keys: bool,
    single_transaction: bool,
    lock_tables: bool,
    insert_mode: str,
    insert_batch_size: int,
    complete_inserts: bool,
    hex_blob: bool,
    job_manager: JobManager,
    job_id: str | None,
) -> ToolRunResult:
    resolved_targets: list[tuple[str | None, list[str]]] = []
    for tgt in db_targets:
        eff_conn = conn.model_copy(update={"database": tgt.database}) if tgt.database else conn
        if tgt.all_tables or not tgt.tables:
            tbls = await with_driver(eff_conn, lambda drv, d=tgt.database: drv.list_tables(d), operation=f"{kind}_list_tables")
        else:
            tbls = list(tgt.tables)
        if tbls:
            resolved_targets.append((tgt.database, tbls))

    total_tables = sum(len(tbls) for _, tbls in resolved_targets)
    if total_tables == 0:
        raise ValueError("No tables found across the selected database(s).")

    owns_job = job_id is None
    if job_id is None:
        job = job_manager.create_job(
            kind,  # type: ignore[arg-type]
            f"{'Backup' if kind == 'backup' else 'SQL Dump'} {conn.name} ({len(resolved_targets)} DB, {total_tables} tables)",
            total_rows=total_tables,
            detail="Preparing...",
            task_kind=kind,  # type: ignore[arg-type]
            task_config={
                "connectionId": conn.id,
                "databases": [d.model_dump(mode="json", by_alias=True) for d in db_targets],
                "outputPath": output_path,
                "outputMode": output_mode,
                "compression": compression,
                "addTimestamp": add_timestamp,
                "includeCreateDatabase": include_create_database,
                "includeSchema": include_schema,
                "includeData": include_data,
                "dropBeforeCreate": drop_before_create,
                "ifNotExists": if_not_exists,
                "includeTriggers": include_triggers,
                "includeViews": include_views,
                "includeRoutines": include_routines,
                "includeEvents": include_events,
                "disableForeignKeys": disable_foreign_keys,
                "singleTransaction": single_transaction,
                "lockTables": lock_tables,
                "insertMode": insert_mode,
                "insertBatchSize": insert_batch_size,
                "completeInserts": complete_inserts,
                "hexBlob": hex_blob,
            },
        )
        job_id = job.id

    total_rows = 0
    all_details: list[str] = []
    db_sqls: list[tuple[str, str]] = []
    progress_offset = 0

    try:
        for db_name, tbls in resolved_targets:
            sql_text, rows_cnt, dets = await _collect_database_sql(
                conn=conn,
                db_name=db_name,
                tables=tbls,
                include_create_database=include_create_database,
                include_schema=include_schema,
                include_data=include_data,
                drop_before_create=drop_before_create,
                if_not_exists=if_not_exists,
                include_triggers=include_triggers,
                include_views=include_views,
                include_routines=include_routines,
                include_events=include_events,
                disable_foreign_keys=disable_foreign_keys,
                single_transaction=single_transaction,
                lock_tables=lock_tables,
                insert_mode=insert_mode,
                insert_batch_size=insert_batch_size,
                complete_inserts=complete_inserts,
                hex_blob=hex_blob,
                job_manager=job_manager,
                job_id=job_id,
                progress_offset=progress_offset,
                total_units=total_tables,
            )
            progress_offset += len(tbls)
            total_rows += rows_cnt
            all_details.extend(dets)
            db_sqls.append((db_name or "default", sql_text))

        out_path = _apply_timestamp(Path(output_path), add_timestamp)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        final_path = out_path

        if compression == "zip" or out_path.suffix.lower() == ".zip":
            zip_path = out_path if out_path.suffix.lower() == ".zip" else out_path.with_suffix(".zip")
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                if output_mode == "per_database" and len(db_sqls) > 1:
                    for dname, sql_text in db_sqls:
                        zf.writestr(f"{dname}.sql", sql_text.encode("utf-8"))
                else:
                    inner = zip_path.with_suffix(".sql").name
                    zf.writestr(inner, "\n\n".join(s for _, s in db_sqls).encode("utf-8"))
            final_path = zip_path
        elif output_mode == "per_database" and len(db_sqls) > 1:
            target_dir = out_path if out_path.suffix == "" else out_path.parent / out_path.stem
            target_dir.mkdir(parents=True, exist_ok=True)
            for dname, sql_text in db_sqls:
                if compression == "gzip":
                    fpath = target_dir / f"{dname}.sql.gz"
                    fpath.write_bytes(gzip.compress(sql_text.encode("utf-8")))
                else:
                    fpath = target_dir / f"{dname}.sql"
                    fpath.write_text(sql_text, encoding="utf-8")
            final_path = target_dir
        elif compression == "gzip" or out_path.suffix.lower() == ".gz":
            gz_path = out_path if out_path.suffix.lower() == ".gz" else Path(f"{out_path}.gz")
            gz_path.write_bytes(gzip.compress("\n\n".join(s for _, s in db_sqls).encode("utf-8")))
            final_path = gz_path
        else:
            out_path.write_text("\n\n".join(s for _, s in db_sqls), encoding="utf-8")
            final_path = out_path

        verb = "Backed up" if kind == "backup" else "Dumped"
        msg = f"{verb} {len(resolved_targets)} DB(s), {total_tables} table(s), {total_rows:,} rows -> {final_path.name}"
        if owns_job:
            job_manager.complete_job(job_id, detail=msg, processed_rows=total_tables)
        return ToolRunResult(
            job_id=job_id,
            status="completed",
            message=msg,
            output_path=str(final_path),
            rows_processed=total_rows,
            details=all_details,
        )
    except Exception as exc:
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise


async def run_backup_tool(
    req: BackupToolRequest,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    conn = get_conn(req.connection_id)
    targets = req.databases or [BackupDatabaseTarget(database=req.database, all_tables=not req.tables, tables=req.tables)]
    compression = req.compression if req.compression != "none" or not req.compress_zip else "zip"
    return await _execute_backup_or_dump(
        kind="backup",
        conn=conn,
        db_targets=targets,
        output_path=req.output_path,
        output_mode=req.output_mode,
        compression=compression,
        add_timestamp=req.add_timestamp,
        include_create_database=req.include_create_database,
        include_schema=req.include_schema,
        include_data=req.include_data,
        drop_before_create=req.drop_before_create,
        if_not_exists=req.if_not_exists,
        include_triggers=req.include_triggers,
        include_views=req.include_views,
        include_routines=req.include_routines,
        include_events=req.include_events,
        disable_foreign_keys=req.disable_foreign_keys,
        single_transaction=req.single_transaction,
        lock_tables=req.lock_tables,
        insert_mode=req.insert_mode,
        insert_batch_size=req.insert_batch_size,
        complete_inserts=req.complete_inserts,
        hex_blob=req.hex_blob,
        job_manager=job_manager,
        job_id=job_id,
    )


async def run_dump_tool(
    req: DumpToolRequest,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    conn = get_conn(req.connection_id)
    targets = req.databases or [BackupDatabaseTarget(database=req.database, all_tables=not req.tables, tables=req.tables)]
    return await _execute_backup_or_dump(
        kind="dump",
        conn=conn,
        db_targets=targets,
        output_path=req.output_path,
        output_mode=req.output_mode,
        compression=req.compression,
        add_timestamp=req.add_timestamp,
        include_create_database=req.include_create_database,
        include_schema=req.create_table,
        include_data=req.include_data,
        drop_before_create=req.drop_table,
        if_not_exists=req.if_not_exists,
        include_triggers=req.include_triggers,
        include_views=req.include_views,
        include_routines=req.include_routines,
        include_events=req.include_events,
        disable_foreign_keys=req.disable_foreign_keys,
        single_transaction=req.single_transaction,
        lock_tables=req.lock_tables,
        insert_mode=req.insert_mode,
        insert_batch_size=req.insert_batch_size,
        complete_inserts=req.complete_inserts,
        hex_blob=req.hex_blob,
        job_manager=job_manager,
        job_id=job_id,
    )


_BLOCK_COMMENT_RE = re.compile(r"/\*(?!\!).*?\*/", re.DOTALL)
_SQL_TOKEN_RE = re.compile(r"['\"`#/;]|--")


def _has_executable_sql(stmt: str) -> bool:
    return bool(_BLOCK_COMMENT_RE.sub("", stmt).strip())


def _iter_sql_statements(lines: Any):
    """Yield SQL statements from a line iterator, respecting quotes, comments, and DELIMITER."""
    delimiter = ";"
    buf: list[str] = []
    in_single = False
    in_double = False
    in_backtick = False
    in_block_comment = False

    for raw_line in lines:
        line = raw_line.lstrip("\ufeff") if not buf and not in_block_comment and not in_single and not in_double and not in_backtick else raw_line
        if not in_single and not in_double and not in_backtick and not in_block_comment:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped[:10].upper() == "DELIMITER " and not "".join(buf).strip():
                buf.clear()
                next_delim = stripped[10:].strip()
                if next_delim:
                    delimiter = next_delim
                continue

        i = 0
        n = len(line)
        while i < n:
            if not in_single and not in_double and not in_backtick and not in_block_comment and delimiter == ";":
                m = _SQL_TOKEN_RE.search(line, i)
                if m is None:
                    buf.append(line[i:])
                    break
                if m.start() > i:
                    buf.append(line[i:m.start()])
                    i = m.start()

            ch = line[i]
            nxt = line[i + 1] if i + 1 < n else ""

            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    buf.append("*/")
                    i += 2
                    continue
                buf.append(ch)
                i += 1
                continue

            if in_single:
                buf.append(ch)
                if ch == "\\" and i + 1 < n:
                    buf.append(nxt)
                    i += 2
                    continue
                if ch == "'":
                    if nxt == "'":
                        buf.append(nxt)
                        i += 2
                        continue
                    in_single = False
                i += 1
                continue

            if in_double:
                buf.append(ch)
                if ch == "\\" and i + 1 < n:
                    buf.append(nxt)
                    i += 2
                    continue
                if ch == '"':
                    if nxt == '"':
                        buf.append(nxt)
                        i += 2
                        continue
                    in_double = False
                i += 1
                continue

            if in_backtick:
                buf.append(ch)
                if ch == "`":
                    if nxt == "`":
                        buf.append(nxt)
                        i += 2
                        continue
                    in_backtick = False
                i += 1
                continue

            if ch == "'":
                in_single = True
                buf.append(ch)
                i += 1
                continue
            if ch == '"':
                in_double = True
                buf.append(ch)
                i += 1
                continue
            if ch == "`":
                in_backtick = True
                buf.append(ch)
                i += 1
                continue
            if ch == "#" or (ch == "-" and nxt == "-" and (i + 2 >= n or line[i + 2] in (" ", "\t", "\r", "\n"))):
                buf.append("\n")
                break
            if ch == "/" and nxt == "*":
                in_block_comment = True
                buf.append("/*")
                i += 2
                continue

            if line.startswith(delimiter, i):
                stmt = "".join(buf).strip()
                buf.clear()
                if stmt and _has_executable_sql(stmt):
                    yield stmt
                i += len(delimiter)
                continue

            buf.append(ch)
            i += 1

    tail = "".join(buf).strip()
    if tail and _has_executable_sql(tail):
        yield tail


def _iter_sql_file_lines(path: Path):
    suffix = path.suffix.lower()
    if suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                yield line
        return
    if suffix == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            members = sorted(n for n in zf.namelist() if n.lower().endswith(".sql"))
            if not members:
                raise ValueError(f"No .sql files found inside archive: {path.name}")
            for member in members:
                with zf.open(member, "r") as raw:
                    for raw_line in raw:
                        yield raw_line.decode("utf-8", errors="replace")
        return
    with path.open("rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            yield line


async def run_sql_import(
    req: SqlImportRequest,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    file_path = req.file_path.strip()
    if not file_path:
        raise ValueError("SQL import requires a file path.")
    src = Path(file_path)
    if not src.is_file():
        raise FileNotFoundError(f"SQL file not found: {file_path}")

    conn = get_conn(req.connection_id)
    if conn.environment == "prod" and not req.allow_destructive:
        raise PermissionError(
            f"Target connection '{conn.name}' is Production. Confirm execution first."
        )

    eff_conn = conn.model_copy(update={"database": req.database}) if req.database else conn
    owns_job = job_id is None
    if job_id is None:
        job = job_manager.create_job(
            "sql_import",
            f"Import SQL {src.name} -> {conn.name}",
            detail="Reading SQL file...",
            task_kind="import",
            task_config={
                "importMode": "sql",
                "targetConnectionId": req.connection_id,
                "targetDatabase": req.database,
                "filePath": file_path,
                "disableForeignKeys": req.disable_foreign_keys,
                "continueOnError": req.continue_on_error,
            },
        )
        job_id = job.id

    async def _run_all(drv: Any) -> tuple[int, int]:
        stmts = _iter_sql_statements(_iter_sql_file_lines(src))
        if hasattr(drv, "execute_script_stream"):
            return await drv.execute_script_stream(
                stmts,
                disable_foreign_keys=req.disable_foreign_keys,
                continue_on_error=req.continue_on_error,
                is_cancelled=lambda: job_manager.is_cancelled(job_id),
                on_progress=lambda n: job_manager.update_job(
                    job_id,
                    processed_rows=n,
                    detail=f"Executed {n} statement(s)...",
                ),
            )
        executed = 0
        errors = 0
        for idx, stmt in enumerate(stmts, start=1):
            if job_manager.is_cancelled(job_id):
                raise RuntimeError("Cancelled by user.")
            try:
                await drv.execute(stmt)
                executed += 1
            except Exception as exc:
                if req.continue_on_error:
                    errors += 1
                else:
                    raise RuntimeError(f"Statement #{idx} failed: {exc}") from exc
            if idx % 25 == 0:
                job_manager.update_job(
                    job_id,
                    processed_rows=executed,
                    detail=f"Executed {executed} statement(s)...",
                )
        return executed, errors

    try:
        executed, errors = await with_driver(eff_conn, _run_all, operation="sql_import")
        msg = f"Executed {executed} SQL statement(s) from {src.name}"
        if errors:
            msg += f" ({errors} error(s) skipped)"
        if owns_job:
            job_manager.complete_job(job_id, detail=msg, processed_rows=executed)
        return ToolRunResult(job_id=job_id, status="completed", message=msg, rows_processed=executed)
    except Exception as exc:
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise


async def run_saved_import_config(
    config: dict[str, Any],
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    job_id: str | None = None,
) -> ToolRunResult:
    file_path = str(config.get("filePath") or config.get("file_path") or "").strip()
    if not file_path:
        raise ValueError("Import task requires a filePath.")
    target_conn_id = str(config.get("targetConnectionId") or config.get("connectionId") or "")
    target_db = config.get("targetDatabase") or config.get("database")
    if config.get("importMode") == "sql" or file_path.lower().endswith((".sql", ".gz", ".zip")):
        req = SqlImportRequest(
            connection_id=target_conn_id,
            database=str(target_db) if target_db else None,
            file_path=file_path,
            continue_on_error=bool(config.get("continueOnError", False)),
            disable_foreign_keys=bool(config.get("disableForeignKeys", True)),
            allow_destructive=bool(config.get("allowDestructive", False)),
            mode=config.get("mode") or "background",
        )
        return await run_sql_import(req, get_conn, job_manager, job_id=job_id)
    target_table = str(config.get("targetTable") or config.get("tableName") or "").strip()
    strategy = str(config.get("strategy") or "create")
    sheet_name = config.get("sheetName")

    conn = get_conn(target_conn_id)
    eff_conn = conn.model_copy(update={"database": target_db}) if target_db else conn
    owns_job = job_id is None

    if job_id is None:
        job = job_manager.create_job(
            "excel_import",
            f"Import {Path(file_path).name} -> {target_table}",
            detail="Reading file...",
            task_kind="import",
            task_config=config,
        )
        job_id = job.id

    try:
        b64 = base64.b64encode(Path(file_path).read_bytes()).decode("ascii")
        preview = preview_excel(b64, sheet_name=sheet_name, has_header=True, driver=conn.driver)
        indices = list(range(len(preview.columns)))
        rows = read_excel_rows_for_import(
            content_base64=b64,
            sheet_name=preview.active_sheet,
            has_header=True,
            source_indices=indices,
        )
        new_cols = [
            ExcelNewColumnSpec(
                source_index=col.source_index,
                source_name=col.source_name,
                target_name=col.target_name,
                data_type=col.inferred_type,
                nullable=col.nullable,
                primary_key=False,
                indexed=False,
                include=True,
            )
            for col in preview.columns
        ]
        mappings = [
            ExcelColumnMapping(
                source_index=col.source_index,
                source_name=col.source_name,
                target_column=col.target_name,
            )
            for col in preview.columns
        ]
        inserted, _ddl = await with_driver(
            eff_conn,
            lambda drv: drv.transfer_tabular(
                table_name=target_table,
                database=target_db,
                strategy=strategy,  # type: ignore[arg-type]
                auto_id_pk=bool(config.get("autoIdPk", False)),
                new_columns=new_cols,
                mappings=mappings,
                rows=rows,
                batch_size=int(config.get("batchSize", 500)),
                is_cancelled=lambda: job_manager.is_cancelled(job_id),
            ),
            operation="import_task",
        )
        msg = f"Imported {inserted:,} rows into {target_table}"
        if owns_job:
            job_manager.complete_job(job_id, detail=msg, processed_rows=inserted)
        return ToolRunResult(job_id=job_id, status="completed", message=msg, rows_processed=inserted)
    except Exception as exc:
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise


async def execute_saved_task(
    task: SavedTask,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    task_store: TaskStore,
    *,
    allow_destructive: bool = False,
    job_id: str | None = None,
) -> ToolRunResult:
    cfg = dict(task.config or {})
    try:
        if task.kind == "transfer":
            req = MultiTransferRequest.model_validate({**cfg, "allow_destructive": allow_destructive or cfg.get("allowDestructive", False)})
            res = await run_multi_transfer(req, get_conn, job_manager, job_id=job_id)
        elif task.kind == "export":
            req = ExportToolRequest.model_validate(cfg)
            res = await run_export_tool(req, get_conn, job_manager, job_id=job_id)
        elif task.kind == "backup":
            req = BackupToolRequest.model_validate(cfg)
            res = await run_backup_tool(req, get_conn, job_manager, job_id=job_id)
        elif task.kind == "dump":
            req = DumpToolRequest.model_validate(cfg)
            res = await run_dump_tool(req, get_conn, job_manager, job_id=job_id)
        elif task.kind == "import":
            res = await run_saved_import_config(cfg, get_conn, job_manager, job_id=job_id)
        else:
            raise ValueError(f"Unsupported task kind: {task.kind}")

        task_store.record_task_run(task.id, "completed", res.message)
        return res
    except Exception as exc:
        task_store.record_task_run(task.id, "failed", str(exc))
        raise


async def execute_task_list(
    task_list: TaskList,
    get_conn: Callable[[str], ConnectionConfig],
    job_manager: JobManager,
    task_store: TaskStore,
    *,
    allow_destructive: bool = False,
    job_id: str | None = None,
) -> ToolRunResult:
    enabled_steps = [s for s in sorted(task_list.steps, key=lambda x: x.order) if s.enabled]
    if not enabled_steps:
        raise ValueError("Task list has no enabled steps.")

    owns_job = job_id is None
    if job_id is None:
        job = job_manager.create_job(
            "task_list",
            f"Task List: {task_list.name}",
            total_rows=len(enabled_steps),
            detail=f"Running {len(enabled_steps)} step(s)...",
        )
        job_id = job.id

    details: list[str] = []
    total_rows = 0
    errors: list[str] = []

    try:
        for idx, step in enumerate(enabled_steps, start=1):
            if job_manager.is_cancelled(job_id):
                raise RuntimeError("Task list cancelled.")
            task = task_store.get_task(step.task_id)
            if not task:
                msg = f"Step {idx}: Task '{step.task_id}' not found (skipped)"
                details.append(msg)
                if task_list.stop_on_error:
                    raise ValueError(msg)
                continue

            job_manager.update_job(
                job_id,
                processed_rows=idx - 1,
                total_rows=len(enabled_steps),
                detail=f"[{idx}/{len(enabled_steps)}] Running '{task.name}'...",
            )
            try:
                res = await execute_saved_task(
                    task,
                    get_conn,
                    job_manager,
                    task_store,
                    allow_destructive=allow_destructive,
                    job_id=job_id,
                )
                total_rows += res.rows_processed
                details.append(f"✓ {task.name}: {res.message}")
            except Exception as exc:
                err = f"✗ {task.name}: {exc}"
                details.append(err)
                errors.append(err)
                if task_list.stop_on_error:
                    raise RuntimeError(err) from exc

            job_manager.update_job(job_id, processed_rows=idx, total_rows=len(enabled_steps))

        summary = (
            f"Completed {len(enabled_steps)} step(s) with {len(errors)} error(s)"
            if errors
            else f"Completed all {len(enabled_steps)} step(s)"
        )
        task_store.record_task_list_run(task_list.id, "completed" if not errors else "partial", summary)
        if owns_job:
            job_manager.complete_job(job_id, detail=summary, processed_rows=len(enabled_steps))
        return ToolRunResult(
            job_id=job_id,
            status="completed" if not errors else "partial",
            message=summary,
            rows_processed=total_rows,
            details=details,
        )
    except Exception as exc:
        task_store.record_task_list_run(task_list.id, "failed", str(exc))
        if owns_job:
            job_manager.fail_job(job_id, str(exc))
        raise
