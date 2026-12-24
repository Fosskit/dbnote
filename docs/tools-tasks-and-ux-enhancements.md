# Implementation Plan: Explorer Active State, Tab Auto-Scroll, Floating Progress Panel & Tools/Tasks Popup

## 1. Database Explorer Active Table Highlight
- **`frontend/src/features/explorer/ExplorerTableNode.vue`**:
  - Add `active?: boolean` prop.
  - Apply `dbn-accent-active font-medium` (matching active connection/query/notebook styling) when `active` is true, and `hover:opacity-85` otherwise.
- **`frontend/src/features/explorer/DatabaseExplorerSidebar.vue`**:
  - Accept `activeTable?: { connectionId: string; database?: string; tableName: string } | null` prop from `App.vue` (derived from `activeTab` when `kind === 'table' || kind === 'table-details'`).
  - Highlight a table node as active when it matches either `selectedExplorerNode` (`kind === 'table'`) or `props.activeTable`.
- **`frontend/src/App.vue`**:
  - Pass `:active-table` computed from `activeTab` to all `DatabaseExplorerSidebar` instances.

## 2. Top Tab Bar Auto-Scroll to Active / Newly Opened Tab
- **`frontend/src/App.vue`**:
  - Bind a template ref map (`tabElRefs`) to each tab item inside the center tab strip (`overflow-x-auto`).
  - Watch `activeTabId` (with `nextTick`) and call `el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' })` so newly opened or selected tabs immediately scroll into view.

## 3. Copied Table Indicator & Floating Progress Panel
- **Bottom Status Bar (`frontend/src/App.vue`)**:
  - Show a compact clipboard pill when `copiedTable` is set: `Copied: <ConnectionName> / <db>.<table>` (with a quick clear `×` button) plus a toggle button for the Floating Progress Panel showing active running job count.
- **Floating Progress Panel (`frontend/src/features/connections/FloatingProgressPanel.vue`)**:
  - Docked bottom-right floating overlay (collapsible/minimizable/expandable, draggable or fixed above status bar).
  - Polls `/api/jobs` (or shares reactive job state) while jobs are running or panel is open; auto-expands when a new background job starts.
  - Displays live progress bars, row counts, duration, status (`running`, `completed`, `failed`, `cancelled`), cancel button, and clear-finished action for **Export, Import, Transfer/Copy, Backup, Dump, and Task Lists**.
  - Shows current `copiedTable` banner inside the panel when expanded if a table is on the clipboard.

## 4. Popup Panel: Tools, Saved Tasks & Task Lists
### 4.1 Backend (`backend/src/dbnote_types/__init__.py`, `dbnote_core/tasks.py`, `dbnote_core/jobs.py`, `dbnote_api/__init__.py`)
- **Job kinds**: Extend `BackgroundJob.kind` to support `"transfer" | "excel_import" | "query" | "export" | "backup" | "dump" | "task_list"`.
- **Task & Task List Persistence (`dbnote_core/tasks.py`)**:
  - Store `SavedTask` (`id`, `name`, `kind`: `'transfer' | 'export' | 'import' | 'backup' | 'dump'`, `config`: dict, `executionMode`: `'realtime' | 'background'`, `autoExecute`: `{ enabled: boolean; scheduleType: 'manual' | 'interval' | 'startup'; intervalMinutes?: number }`, `lastRunAt`, `lastStatus`) and `TaskList` (`id`, `name`, `description`, `stopOnError`: boolean, `autoExecute`, `steps`: `[{ taskId, enabled, order }]`, `lastRunAt`, `lastStatus`) in `.dbnote-data/tasks.json`.
  - Add CRUD endpoints: `GET/POST /api/tasks`, `PUT/DELETE /api/tasks/{id}`, `POST /api/tasks/{id}/run` (supports `mode: 'realtime' | 'background'`), `GET/POST /api/task-lists`, `PUT/DELETE /api/task-lists/{id}`, `POST /api/task-lists/{id}/run`.
- **Tool Runners (`dbnote_core/tool_runners.py` or `dbnote_api/__init__.py`)**:
  - **Multi-Table Transfer**: Execute batch table transfer across databases/servers with per-table progress updates in `JobManager` and `prod` safety (`allow_destructive`).
  - **Export**: Export table(s) or SQL query to `csv`, `json`, `xlsx`, or `sql` file path.
  - **Import**: Run saved Excel/CSV/JSON import into target table.
  - **Backup**: Backup selected tables or full database with options (`includeSchema`, `includeData`, `dropBeforeCreate`, `includeIndexes`, `includeTriggers`, `compressZip`, `outputPath`).
  - **Dump**: Generate `.sql` logical dump (`dropTable`, `createTable`, `insertBatchSize`, `disableForeignKeys`, `outputPath`).
  - **Task List Runner**: Sequentially execute enabled steps in a `TaskList`, updating a parent `task_list` `BackgroundJob` with step-by-step progress and respecting `stopOnError`.

### 4.2 Frontend (`frontend/src/features/tools/ToolsPopupPanel.vue` + `api.ts` + `App.vue`)
- **Launcher**: Add a **Tools & Tasks** button in the top bar / left rail / bottom status bar to open `ToolsPopupPanel.vue`.
- **ToolsPopupPanel.vue** (Popup Panel with clean sidebar/tabs, using `dbn-*` tokens, `<AppIcon>`, `AppSelect`, `AppCheckbox`):
  1. **Tools Tab** (sub-views: `Data Transfer`, `Export`, `Import`, `Backup`, `Dump`):
     - **Data Transfer**: Source server/db + multi-table checklist (Select All / Filter), target server/db, strategy (`create`, `drop_create`, `append`, `truncate_insert`, `replace`), `prod` confirmation guard, **Run Now (Real-time / Background)**, and **Save as Task**.
     - **Export / Import / Backup / Dump**: Dedicated option forms with file/folder picker (via pywebview/backend or path input), **Run Now**, and **Save as Task**.
  2. **Saved Tasks Tab**:
     - List saved tasks with kind badge, source/target summary, last run status/time, auto-execute badge, **Run (Real-time)**, **Run in Background**, **Edit**, **Duplicate**, **Delete**.
  3. **Task Lists Tab**:
     - Create/edit named Task Lists, add saved Tasks as steps, reorder steps (up/down), toggle step enabled, toggle `Stop on Error`, configure auto-execute, and **Run Task List** (real-time step log or background tracked in Floating Progress Panel).
