# DBNote

**DBNote** is a modern desktop database workspace and interactive SQL notebook built for **SQLite**, **MariaDB / MySQL**, **ClickHouse**, and **Redis**.

---

## Screenshots

### Dark Mode
![DBNote Dark Mode](docs/images/dbnote-dark.png)

### Light Mode
![DBNote Light Mode](docs/images/dbnote-light.png)

---

## Key Features

- **Multi-Engine Support**: SQLite, MariaDB / MySQL, ClickHouse, and Redis with optional **SSH Tunneling** and an in-app **Driver Manager**.
- **Intelligent SQL Editor**: Powered by CodeMirror 6 with schema-cached autocomplete (databases, tables, columns, and table aliases), real-time semantic diagnostics, SQL formatting, multi-cursor/smart selection, and manual/auto transactions.
- **Database Explorer & Inline Data Editor**: Browse Tables, Columns, Indexes, Foreign Keys, Triggers, and DDL; edit rows inline with `WHERE` filtering and sorting.
- **Production (`PROD`) Safeguards**: Visual `PRODUCTION` indicators and confirmation prompts before running write or destructive queries/mutations on `PROD` connections.
- **Interactive Notebooks & Snapshot Analytics**: Run SQL/Markdown notebooks, save immutable result snapshots, and analyze them with grouping, aggregation, charts, diff comparison, and column statistics.
- **Tools, Data Transfer & Automation**: Stream table transfers across servers with configurable batch sizes and DDL cloning, multi-database/table backups & dumps, Excel/CSV import with date/type inference, reusable **Task Lists**, **Cron** scheduling, and a live **Progress & Activity** monitor.
- **Customizable Dockable Workspace**: Drag panels across 6 dock zones, persist workspace layout/tabs/theme, customize Dark/Light mode, accent colors, icon sets, corner rounding, and fonts (including Khmer Unicode and JetBrains Mono).

---

## Quick Start (Local Development)

### Prerequisites
- Python 3.12+
- Node.js 20+ and `pnpm`

### 1. Backend
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e backend
$env:PYTHONPATH = "backend\src"
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8787 --reload
```

### 2. Frontend
```powershell
pnpm --dir frontend install
pnpm --dir frontend dev
```
Open `http://localhost:5173` in your browser (or launch the desktop shell with `.\.venv\Scripts\python.exe -m desktop`).

---

## Documentation

- [User Guide](docs/USER_GUIDE.md) — Connections, SQL Editor shortcuts, PROD safeguards, Notebooks, Snapshot Analytics, Tools & Automation, and Appearance.
- [Developer Guide](docs/DEVELOPER_GUIDE.md) — Architecture, package layout, local dev workflow, adding drivers, UI guidelines, and building/releasing installers.
