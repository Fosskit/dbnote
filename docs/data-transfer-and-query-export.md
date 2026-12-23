# Data Transfer & Query Result Export Plan

1. **Shared Backend Transfer Engine (`dbnote_drivers/transfer.py` + `dbnote_formats/excel_import.py`)**:
   - Reuse `infer_column_type` and `sanitize_sql_identifier` for Excel, Query Results, and Source Tables.
   - Extract shared `write_tabular_to_table(driver, target_spec, rows)` supporting strategies:
     - `create`: Create new table + batch insert.
     - `drop_create`: Backup existing table (`<table>_bak_<ts>`), create new table & insert rows, drop backup on success (restore backup on failure).
     - `append`: Batch `INSERT INTO` mapped columns.
     - `truncate_insert`: `TRUNCATE TABLE` (or `DELETE FROM` on SQLite) + batch insert inside transaction.
     - `replace`: `REPLACE INTO` (MySQL/MariaDB) / `INSERT OR REPLACE INTO` (SQLite).
   - Endpoints:
     - `POST /api/transfer/infer-columns` (infer types from query result rows or source table)
     - `POST /api/transfer/rows` (export query result rows to existing/new table)
     - `POST /api/transfer/table` (server-to-server table copy with strategy & column mapping)

2. **Shared Frontend Transfer Dialog (`TableTransferDialog.vue`)**:
   - Supports both **Paste Table** (cross-server) and **Export Query Result to Table**.
   - Lets user choose Target Connection, Database, Strategy (`Create New`, `Drop + Create (Safe Backup)`, `Append`, `Truncate + Insert`, `Replace`), Column Types/PK/Index (for create/drop_create) or Column Mapping (for existing).

3. **UI Entry Points**:
   - **Database Explorer (`DatabaseExplorerSidebar.vue`)**: Right-click Table -> `Copy Table`; Right-click Database -> `Paste Table...` (enabled when a table is copied).
   - **Query & Notebook Results (`App.vue`, `NotebookBlockCard.vue`)**: `Export to Table` button next to result stats.

4. **Background Jobs & Transfers Panel (`JobManager` + `JobsPanel.vue`)**:
   - Track all `transfer`, `excel_import`, and `query` executions in `JobManager` (`GET /api/jobs`, `POST /api/jobs/{id}/cancel`, `DELETE /api/jobs/finished`).
   - Dockable `Jobs & Transfers` panel (`PanelId = "jobs"`) with live progress bars, row counters (`processed / total`), step status, and running badge on the activity bar.
