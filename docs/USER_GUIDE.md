# DBNote User Guide

**DBNote** is a desktop-first database workspace and interactive SQL notebook for **SQLite**, **MariaDB / MySQL**, **ClickHouse**, and **Redis**.

---

## 1. Connections & SSH Tunnels

- Open the **Connections** panel in the left dock (or press the `+` button in its header) to create a connection or group.
- Supported engines:
  - **SQLite** — local `.db` / `.sqlite` file or `:memory:`.
  - **MariaDB / MySQL** — host, port, username, password, default database, optional SSL and **SSH Tunnel**.
  - **ClickHouse** — HTTP/HTTPS interface with host, port, credentials, and optional **SSH Tunnel**.
  - **Redis** — host, port, database index, optional password and **SSH Tunnel**.
- **Environment Tag (`DEV` / `STAGING` / `PROD`)**:
  - Tagging a connection as **Production (`PROD`)** enables built-in safety guards across the SQL Editor and Data Editor.
- **Active Sessions**:
  - Open the **Active Sessions** panel to inspect active connection leases, running queries, and disconnect or cancel sessions per connection.

---

## 2. Driver Manager

Optional database drivers (`pymysql`, `clickhouse-connect`, `redis`, `sshtunnel`) are managed in **Driver Manager** (available from the Connections panel header or connection dialog):
- Install missing drivers directly inside the app into `.dbnote-data/drivers/packages/` (or `%LOCALAPPDATA%\DBNote\drivers\packages\` in installed builds).
- Refresh the driver manifest from a custom URL if needed.

---

## 3. Database Explorer & Data Editor

- **Tree Navigation**:
  - Click a **table** to open its **Data Preview** tab (`page 1` auto-loads).
  - Expand a table node to browse **Columns**, **Indexes**, **Foreign Keys**, and **Triggers**.
  - Right-click any connection, database, or table for context-menu actions: **View Detail** (Columns, Indexes, Foreign Keys, Triggers, DDL), **New Query**, **Import Excel**, **Copy Table**, and **Paste Table**.
- **Inline Data Editor**:
  - Filter rows with `WHERE` clauses, sort columns, edit cells inline, insert/delete rows, and commit changes.
  - On **PROD** connections, write mutations prompt for explicit confirmation.

---

## 4. Production (`PROD`) Safeguards

When working against a `PROD` connection:
- A prominent **PRODUCTION** badge appears in the Query Editor toolbar and Table Data toolbar.
- Executing write or destructive SQL (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `TRUNCATE`, `ALTER`, etc.) or mutating table rows requires explicit confirmation via the **Production Confirmation** dialog before execution.

---

## 5. Intelligent SQL Editor & Shortcuts

DBNote uses **CodeMirror 6** with schema-aware SQL intelligence:
- **Schema Caching**: Databases, tables, and columns are cached per connection for fast autocomplete (including table aliases like `FROM db.claims c WHERE c.`).
- **Real-Time Diagnostics**: Syntax and semantic checks highlight missing databases, tables, or columns.
- **Toolbar & Keyboard Shortcuts**:
  - `Ctrl+Enter` — Run query (or selected statement)
  - `Ctrl+F` — Find & Replace inside editor (global **Find File** outside editor)
  - `Ctrl+/` — Toggle line comment
  - `Ctrl+D` — Duplicate line
  - `Ctrl+C` (without selection) — Copy entire line
  - `Alt+Up` — Expand smart selection
  - `Ctrl+Shift+L` — Select current SQL statement
  - `Shift+Alt+F` — Format SQL
- **Quick Search Modals (Global)**:
  - `Ctrl+T` — Find Table
  - `Ctrl+Q` — Find Saved Query
  - `Ctrl+N` — Find Notebook Page
  - `Ctrl+F` — Find File (when focus is outside `.cm-editor`)
  - `Ctrl+Shift+F` — Search across file and query contents
- **Transactions & Exports**:
  - Toggle **Tx: Auto / Manual** to batch statements and **Commit** or **Rollback** explicitly.
  - Filter, sort, and export query results to **CSV**, **JSON**, or directly to a database table (**Export to Table**).

---

## 6. Notebooks & Snapshot Analytics

- **Notebooks**: Organize SQL and Markdown cells into pages. Run cells against any connection and capture query outputs as immutable **Snapshots**.
- **Snapshot Analytics**: Open any snapshot from the **Snapshots** panel to analyze data with:
  - **Data Grid** (search, sort, filter)
  - **Group & Aggregate** (drag fields to group, customize aggregation metrics)
  - **Charts** (bar/line/pie visualizations)
  - **Compare** (diff two snapshots)
  - **Stats** (column-level summary statistics)

---

## 7. Tools, Tasks & Progress Activity

Open **Tools** from the left activity bar to launch and save reusable operations:
- **Data Transfer**: Stream tables between databases or servers in configurable batches (`create`, `drop_create` with backup-first safety, `append`, `truncate_insert`, `replace`), with **Advanced Options** (clone source DDL, batch size, disable FK/unique checks, insert ignore).
- **Backup & Dump**: Multi-database and multi-table backup/dump with engine-appropriate options.
- **Export & Import**: Export tables/queries or import `.xlsx` / `.csv` files with automatic date/datetime and column type inference.
- **Saved Tasks & Task Lists**: Save any operation as a reusable task, chain multiple tasks into a **Task List**, and optionally schedule execution via **Cron** (days of week, day of month, hour/minute).
- **Progress & Activity**: Monitor live and recent background jobs (up to 100 finished jobs retained), cancel running jobs, or inspect past jobs to re-run or convert into a saved task.

---

## 8. Workspace, Appearance & Updates

- **Dockable Panels**: Drag panel headers between `left`, `inner-left`, `inner-bottom`, `inner-right`, `right`, and `bottom` dock zones, and resize splitters freely.
- **Workspace Persistence**: Open tabs (SQL text restored without auto-running; table previews auto-load page 1), panel layout, expanded explorer nodes, and theme settings persist across restarts.
- **Appearance**: Customize **Dark / Light** mode, gray scale, accent color, icon theme, corner rounding, and fonts (**General**, **Khmer Unicode** including Kantumruy Pro / Noto Sans Khmer, and **Console** including JetBrains Mono / Fira Code).
- **In-App Updates**: Check for **Beta** or **Stable** updates from the bottom status bar and download/apply installers directly.
