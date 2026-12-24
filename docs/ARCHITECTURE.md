# DBNotebook — Architecture & Feature Reference

> Guide for developers and AI agents working on **DBNotebook** (`d:\Projects\fosskit\dbnote`).
> Always follow `.agents/rules/ui-guidelines.md` (use `dbn-*` theme tokens, `<AppIcon>`, `AppSelect`, `AppCheckbox`, and **DBNotebook** branding).

---

## 1. Tech Stack & Entry Points

| Layer | Technology | Entry Point |
| --- | --- | --- |
| Desktop Shell | Python 3.13 + `pywebview` (WebView2) + Win32 frameless Aero Snap | `desktop_win.py`, `win32_frame.py` |
| Backend API | FastAPI + Uvicorn + Pydantic (`CamelModel`) | `backend/src/dbnote_api/__init__.py` |
| Frontend UI | Vue 3 (`<script setup lang="ts">`) + TypeScript + Vite + Tailwind CSS v4 + CodeMirror 6 | `frontend/src/App.vue`, `frontend/src/main.ts` |

### Build & Verification Commands
- **Python syntax check**: `..\dbnote\.venv\Scripts\python.exe -m compileall ..\dbnote\backend\src ..\dbnote\desktop_win.py`
- **Frontend typecheck & bundle**: `pnpm --dir ..\dbnote\frontend build` (`vue-tsc --noEmit && vite build`)

---

## 2. Backend Architecture (`backend/src/`)

### `dbnote_types/__init__.py`
- All API models inherit `CamelModel` (auto-converts `snake_case` Python fields to `camelCase` JSON).
- Key models: `ConnectionConfig`, `ConnectionGroup`, `DriverStatus`, `QueryRequest`, `QueryResult`, `TableDetails`, `TableAlterRequest`, `ExcelPreviewResponse`, `ExcelImportRequest`, `TableTransferRequest`, `RowsTransferRequest`, `BackgroundJob`, `ActiveConnectionsSnapshot`, `NotebookMeta`, `NotebookPage`, `NotebookSnapshot`, `SnapshotSummary`, `ContentSearchMatch`, `SqlFileNode`, `AttachedFolder`.

### `dbnote_core/`
- `ConnectionStore` (`__init__.py`): Persists groups and encrypted connection configs.
- `DriverManager` (`__init__.py`): Installs optional DB drivers (`pymysql`, `clickhouse-connect`, `redis`) into `.dbnote-data/drivers/packages` using manifest URLs.
- `NotebookStore` (`__init__.py`): Manages notebooks (standard & diary mode), pages, atomic JSON snapshots, and `list_snapshots()` enrichment.
- `QueryStore` (`__init__.py`): Persists saved SQL queries.
- `SqlFileStore` (`sql_files.py`): Multi-root `.sql`/`.txt`/`.md` manager (`default::` -> `.dbnote-data/sql-files`, plus user-attached folders in `sql_roots.json`) and `search_content()`.
- `TransactionManager` (`transactions.py`): Holds manual transaction sessions (`begin`, `execute_in_tx`, `commit`, `rollback`, `list_sessions`).
- `JobManager` (`jobs.py`): Thread-safe tracker for `query`, `excel_import`, `export`, and `transfer` jobs with live progress, row counts, duration, and cancellation.
- `QueryService` (`__init__.py`): Enforces `read_only` and `prod` destructive-SQL guards and routes execution through `TransactionManager` or `with_driver()`.

### `dbnote_drivers/__init__.py`
- **Drivers**: `SqliteDriver` (`aiosqlite`), `MariaDbDriver` (MariaDB & MySQL via `pymysql`), `ClickHouseDriver` (`clickhouse-connect`), `RedisDriver` (`redis`), wrapped by `maybe_ssh_tunnel` (`ssh_tunnel.py`).
- **Flood Protection & Active Leases**: `with_driver()` acquires a per-connection `asyncio.Semaphore(MAX_CONCURRENT_PER_CONNECTION = 4)` and registers active leases (`list_active_leases()`).
- **Query Cancellation**: `register_query_canceller()` / `cancel_active_query()` / `cancel_queries_for_connection()` (`conn.interrupt()` for SQLite, `KILL QUERY <thread_id>` for MySQL/MariaDB, `KILL QUERY WHERE query_id = ... SYNC` for ClickHouse).
- **Schema & DDL**: `get_table_details()` (columns, indexes, foreign keys, triggers, DDL with per-query error resilience) and `alter_table()` (`add_column`, `drop_column`, `modify_column`, `add_index`, `drop_index`, `add_fk`, `drop_fk`, `drop_trigger`).
- **Unified Transfer Engine (`transfer_tabular`)**: Shared by Excel Import, Query Result Export, and Cross-Server Table Copy/Paste. Supports `create`, `drop_create` (renames existing table to `<table>__bak_<ts>`, populates new table, drops backup on success or restores on failure), `append`, `truncate_insert`, and `replace`.

### `dbnote_formats/excel_import.py`
- `openpyxl` (`read_only=True, data_only=True`) preview & row extraction.
- Multi-format date/datetime parsing (`YYYY-MM-DD`, `MM/DD/YYYY`, `DD/MM/YYYY`, `23-Dec-2026`, ISO timestamps) with per-column `DD/MM` vs `MM/DD` auto-detection.
- Driver-specific SQL type inference (`infer_column_type`).

### `dbnote_api/__init__.py`
- Global `@app.exception_handler(Exception)` ensures unhandled errors return clean JSON `400 { "detail": "..." }` instead of `500 Internal Server Error`.
- Endpoints cover connections, drivers, schema cache, table details/alter, query execution/cancel, Excel preview/execute, `/api/transfer/*`, `/api/jobs*`, `/api/sql-files*` (including `/attach`), `/api/queries*`, `/api/notebook/*`, `/api/search/content`, and `/api/sql/*`.

---

## 3. Frontend Architecture (`frontend/src/`)

### Theme, Icons & Bundled Fonts
- `composables/useTheme.ts` + `style.css` + `AppearanceDialog.vue`:
  - Modes (`dark`/`light`), Base Gray (`neutral`/`zinc`/`slate`/`stone`), Accent Color, 5 Icon Sets (`AppIcon.vue`: `lucide`, `mdi`, `heroicons`, `fa6-solid`, `solar`).
  - Typography: `khmerFont` (default `"Khmer OS Content"`, plus `"Kantumruy Pro"`, `"Noto Sans Khmer"`, etc.), `generalFont`, and `consoleFont` (default `"JetBrains Mono"`).
  - Bundled offline via `@fontsource/*` imports in `main.ts`.
- **UI Primitives (`components/ui/`)**:
  - `AppIcon.vue`: Semantic icon wrapper across all 5 icon sets.
  - `AppSelect.vue`: `<Teleport to="body">` fixed-position dropdown (never clipped by `overflow-auto` containers).
  - `AppCheckbox.vue`: Theme-aware checkbox.
  - `AppContextMenu.vue`: Viewport-clamped floating context menu.
  - `QuickSearchModal.vue`: Keyboard-driven palette (`Ctrl+T`, `Ctrl+Q`, `Ctrl+N`, `Ctrl+F`, `Ctrl+Shift+F`).

### Dockable Workspace & Persistence
- `composables/useWorkspaceLayout.ts` + `DockPanelHost.vue`: 6 dock zones (`left`, `inner-left`, `inner-right`, `right`, `inner-bottom`, `bottom`), drag-and-drop relocation, and resizable splitters.
- `App.vue` persists `dbnote.openTabs.v1`, `dbnote.activeTabId.v1`, and `dbnote.activeConnectionId.v1` in `localStorage` so reopening restores the exact workspace.

### Database Explorer, Table Data & Transfer
- `DatabaseExplorerSidebar.vue` + `ExplorerTableNode.vue`:
  - Clicking a table row opens **Table Data**; clicking the chevron (`>`) expands **Columns**, **Indexes**, **Foreign Keys**, and **Triggers**.
  - Context menus on Connections, Databases (`Paste Table...`, `Import Excel Here...`), Tables (`Open Table Data`, `View Detail`, `New SELECT Query`, `Copy Table Data`, `Copy Qualified Name`), and Columns.
- `TablePreviewTab.vue` + `TableDetailsTab.vue`: Unified table tab combining **Data** (inline edit, staging, pagination), **Columns**, **Indexes**, **Foreign Keys**, **Triggers**, and **DDL**.
- `ExcelImportDialog.vue` & `TableTransferDialog.vue`: Spacious modals for Excel import, cross-server Copy/Paste Table, and Query Result **Export to Table**.
- `ActiveConnectionsPanel.vue` & `JobsPanel.vue`: Dockable panels for active server leases/manual transactions and live job progress bars.

### SQL Code Editor (`features/editor/`)
- `SqlCodeEditor.vue` & `sqlTheme.ts`: CodeMirror 6 with unified single-bar Query Toolbar in `App.vue` (`flush` + `:show-toolbar="false"`).
- `sqlCompletion.ts`: Clause-aware SQL completion, alias/CTE resolution, auto-popup on `.`, and on-demand table/column caching (`useSchemaCache.ts`).
- `sqlSemanticLint.ts`: Real-time validation of database, table, alias, and column existence against cached schemas.

### Notebooks, Diary & Snapshot Analytics (`features/notebook/`)
- `NotebooksSidebar.vue`, `NotebookPageView.vue`, `NotebookBlockCard.vue`, `NotebookSnapshotModal.vue`: Standard & timestamped Diary notebooks with SQL/note steps and JSON snapshots.
- `SnapshotsSidebar.vue` + `SnapshotAnalyticsTab.vue`:
  - `Data & Filter`: Multi-rule column filter builder, sorting, CSV export.
  - `SnapshotGroupView.vue`: Drag-and-drop multi-field **Group By** + multi-metric aggregations (`COUNT`, `COUNT DISTINCT`, `SUM`, `AVG`, `MIN`, `MAX`, `MEDIAN`, `% OF TOTAL`) + grand total footer.
  - `SnapshotChartView.vue`: Theme-aware SVG Bar, Line, Area, and Pie charts.
  - `SnapshotCompareView.vue`: Diff against another snapshot by key column or row position.

---

## 4. Keyboard Shortcuts

### Global
- `Ctrl+T`: Find Table
- `Ctrl+Q`: Find Query
- `Ctrl+N`: Find Notebook / Page
- `Ctrl+F`: Find File (outside `.cm-editor`; keeps in-editor Find inside CodeMirror)
- `Ctrl+Shift+F`: Global Content Search (SQL files & saved queries)
- `Ctrl+C` / `Ctrl+V` (in Database Explorer): Copy Table Data / Paste Table

### SQL Editor
- `Ctrl+Enter`: Run selection or statement at cursor
- `Ctrl+C` (no selection): Copy entire line
- `Ctrl+D`: Duplicate line
- `Ctrl+/`: Toggle line comment (`--`)
- `Alt+Click` / `Ctrl+Alt+Up` / `Ctrl+Alt+Down` / `Alt+Drag`: Multi-cursor & box selection
- `Ctrl+Shift+D` / `Alt+J`: Select next occurrence
- `Ctrl+Alt+D`: Select all occurrences
- `Shift+Alt+F`: Format SQL | `Alt+Up`: Smart expand | `Ctrl+Shift+L`: Select statement
