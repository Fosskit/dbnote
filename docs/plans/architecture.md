# dbnote Architecture Plan

## Stack
- **Backend**: Python 3.13 + FastAPI + Uvicorn + Pydantic v2 + `sqlglot` + `keyring` + `aiosqlite`
- **Frontend**: Vue 3 + TypeScript + Vite + Tailwind CSS + Pinia
- **Desktop**: Windows-first (local Web + optional Tauri 2 / PyWebView wrapper later)

## Layered Packages (`backend/src/`)
1. `dbnote_types` — Pydantic DTOs (connections, DBeaver-style groups, schema objects, query results, notebooks/pages/blocks/snapshots).
2. `dbnote_sql` — Dialect metadata, statement splitting, SQL risk classification.
3. `dbnote_drivers` — Uniform async driver protocol + SQLite starter driver (expandable to Postgres, MySQL, SQL Server, DuckDB).
4. `dbnote_formats` — JSON / CSV / XLSX export helpers.
5. `dbnote_core` — File-backed connection/group store, query execution + safety guard, file-backed Notebook & paginated JSON snapshot store.
6. `dbnote_api` — FastAPI REST endpoints (`/api/connections`, `/api/groups`, `/api/query`, `/api/notebook`).

## Roadmap
1. **Phase 1 (Scaffold)**: Core layers, Connection Groups, SQLite driver, Query & Notebook APIs, Vue 3 workspace shell.
2. **Phase 2**: Database Explorer (lazy schema/table/view/index tree + DDL).
3. **Phase 3**: Table Data Viewer & Inline Editor (server pagination, staged edits, SQL preview).
4. **Phase 4**: Multi-tab SQL Console + Local `.sql` File Explorer.
5. **Phase 5**: Full Notebook polish (Markdown + SQL blocks, JSON snapshots, inline pagination, popup viewer, export).
