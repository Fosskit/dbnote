# DBNote Developer Guide

**DBNote** is a Python + FastAPI backend paired with a Vue 3 + TypeScript + Tailwind CSS v4 frontend, packaged for desktop via **PyWebView** (with browser mode supported for local development).

---

## 1. Architecture Overview

```text
dbnote/
├── backend/
│   └── src/
│       ├── api/
│       │   ├── __init__.py        # FastAPI app setup, SPA mount, scheduler startup
│       │   ├── deps.py            # Shared store/service singletons & require_conn
│       │   └── routers/           # Modular APIRouters (connections, explorer, queries, transfer, notebooks, tools, system)
│       ├── core/                  # Business logic & persistence (stores, jobs, queries, updater, tool_runners, workspace)
│       ├── drivers/
│       │   ├── __init__.py        # Public re-export facade
│       │   ├── base.py            # DatabaseDriver Protocol, lease pool, cancellers, stream_transfer_table
│       │   ├── sqlite.py          # SqliteDriver & _SqliteBatchWriter
│       │   ├── mariadb.py         # MariaDbDriver & _MariaDbBatchWriter
│       │   ├── clickhouse.py      # ClickHouseDriver & _ClickHouseBatchWriter
│       │   ├── redis_driver.py    # RedisDriver
│       │   └── ssh_tunnel.py      # SSH tunnel context manager
│       ├── formats/               # Excel/CSV import & type inference
│       ├── models/                # Pydantic schemas & request/response models
│       ├── sql/                   # SQL syntax validation, formatting & risk classification
│       └── desktop.py             # PyWebView desktop entrypoint
├── frontend/
│   ├── src/
│   │   ├── App.vue                # Main workspace shell, tab strip, global shortcuts, modals
│   │   ├── style.css              # Theme CSS variables (--dbn-*) & utility classes
│   │   ├── components/
│   │   │   ├── layout/            # DockPanelHost, DockPanelContent, PanelHeaderActions
│   │   │   └── ui/                # AppIcon, AppSelect, AppCheckbox, AppContextMenu, QuickSearchModal
│   │   ├── composables/           # useTheme, useWorkspaceLayout
│   │   ├── features/              # Feature-sliced UI (connections, editor, explorer, files, notebook, query, settings, tools)
│   │   └── lib/api.ts             # Typed REST client
│   └── vite.config.ts             # Vite + Tailwind v4 + manual vendor chunking
├── packaging/                     # PyInstaller spec & Inno Setup / macOS / Linux packaging scripts
└── docs/                          # User & developer documentation
```

---

## 2. Local Development Workflow

### Prerequisites
- Python 3.12+ with `.venv` created in the repo root (`dbnote/.venv`)
- Node.js 20+ and `pnpm`

### Backend Setup
```powershell
cd d:\Projects\fosskit\dbnote
.\.venv\Scripts\python.exe -m pip install -e backend
```
Run the API server in dev mode:
```powershell
$env:PYTHONPATH = "backend\src"
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8787 --reload
```

### Frontend Setup
```powershell
pnpm --dir frontend install
pnpm --dir frontend dev
```
The Vite dev server runs on `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:8787`.

### Desktop Shell (PyWebView)
```powershell
$env:PYTHONPATH = "backend\src"
.\.venv\Scripts\python.exe -m desktop
```

---

## 3. Adding a New Database Driver

1. **Create Driver Module**: Add `backend/src/drivers/<engine>.py` implementing `DatabaseDriver` (and optionally `stream_table_batches` + `create_batch_writer` for streaming transfers).
2. **Register in `drivers/base.py` & `drivers/__init__.py`**: Add the driver branch in `open_driver()` and re-export the class in `drivers/__init__.py`.
3. **Model & Driver Manager**: Add the driver identifier to `DriverKind` in `models/__init__.py` and package metadata in `core/driver_manager.py` if it requires an installable client library.
4. **Frontend UI**: Add the driver option to `ConnectionDialog.vue` and SQL dialect mapping in `features/editor/SqlCodeEditor.vue` and `features/editor/sqlCompletion.ts`.

---

## 4. UI & Theme Guidelines

- Always use semantic `dbn-*` CSS utility classes and `--dbn-*` variables from `frontend/src/style.css` (`dbn-bg`, `dbn-panel`, `dbn-elevated`, `dbn-border`, `dbn-text`, `dbn-muted`, `dbn-input`, `dbn-accent-btn`).
- Ensure every component works cleanly in both **Dark** and **Light** modes (avoid hardcoded `bg-zinc-900` or `text-white` on theme-adaptive surfaces).
- Use `AppIcon` (`components/ui/AppIcon.vue`) so icons follow the user's selected icon theme.
- Heavy dialogs and analytics views should be loaded via `defineAsyncComponent` in `App.vue` to keep initial startup fast.

---

## 5. Building & Releasing

### Production Frontend Build
```powershell
pnpm --dir frontend build
```
Outputs to `frontend/dist/`, which `api/__init__.py` serves automatically when `DBNOTE_FRONTEND_DIST` (or `frontend/dist`) exists.

### Verification Checks
```powershell
# Frontend TypeScript + Vite bundle check
pnpm --dir frontend build

# Backend syntax + FastAPI import smoke check
.\.venv\Scripts\python.exe -m py_compile backend\src\api\__init__.py backend\src\drivers\base.py
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'backend/src'); import api; print(len(api.app.openapi()['paths']))"
```

### Installers & GitHub Releases
- **Windows**: Built via PyInstaller (`packaging/dbnote.spec`) + Inno Setup (`packaging/windows/dbnote.iss`), installing into the user profile (`%LOCALAPPDATA%\Programs\DBNote`) without admin privileges.
- **Automated Releases**: Pushing a tag `v*` triggers `.github/workflows/release.yml` to build Windows, macOS, and Linux artifacts and publish a GitHub Release compatible with DBNote's in-app updater (`core/updater.py`).
