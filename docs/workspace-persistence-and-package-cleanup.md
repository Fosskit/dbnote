# Workspace Persistence & Package Prefix Cleanup

## 1. Backend Package Cleanup (`backend/src/`)
- Renamed `dbnote_api` -> `api`, `dbnote_core` -> `core`, `dbnote_drivers` -> `drivers`, `dbnote_formats` -> `formats`, `dbnote_sql` -> `sql`, and `dbnote_types` -> `models` (avoiding Python stdlib `types` collision).
- Updated imports in `backend/src/**`, `desktop_win.py`, and `dev.ps1`.

## 2. Full Workspace & Activity Persistence
- **`core/workspace.py` (`WorkspaceStore`)**: Persists `tabs`, `activeTabId`, `activeConnectionId`, `layoutPanels`, `layoutSizes`, `explorerExpandedConns`, `explorerExpandedDbs`, and `theme` in `DATA_DIR / "workspace.json"` via `GET /api/workspace` and `PUT /api/workspace`.
- **`core/jobs.py` (`JobManager`)**: Persists the last 100 jobs to `DATA_DIR / "jobs.json"` and marks any interrupted `"running"`/`"queued"` jobs as `"cancelled"` on startup.
- **Frontend Sync (`App.vue`, `useWorkspaceLayout.ts`, `useTheme.ts`, `DatabaseExplorerSidebar.vue`)**: Hydrates workspace state on startup (restoring query SQL without auto-executing; table tabs auto-load page 1) and debounces `PUT /api/workspace` saves with `beforeunload` keepalive flush.
- **Desktop Shell (`desktop_win.py`)**: Sets `storage_path=str(DATA_DIR / "webview")` with `private_mode=False` (window size/position intentionally not persisted).
