# Snapshot Manager & Data Analytics Plan

1. **Backend (`NotebookStore` & `/api/notebook/snapshots`)**:
   - Add `SnapshotSummary` model with notebook/page/block context, row count, columns, and timestamps.
   - Add `NotebookStore.list_snapshots()` and `GET /api/notebook/snapshots`.

2. **Dockable Snapshots Panel (`SnapshotsSidebar.vue`)**:
   - Register `PanelId = "snapshots"` in `useWorkspaceLayout.ts` and `App.vue` activity bar.
   - List all saved snapshots (search, group by notebook, open in analytics tab, compare, delete).

3. **Snapshot Analytics Tab (`SnapshotAnalyticsTab.vue`)**:
   - **Data & Filter**: Multi-rule column filter builder + global search + sorting + pagination + CSV/JSON export of filtered rows.
   - **Group & Aggregate**: Group-by columns + `COUNT`, `SUM`, `AVG`, `MIN`, `MAX`, `COUNT DISTINCT`.
   - **Charts**: Interactive SVG charts (Bar, Line, Area, Pie) from raw or grouped data with hover tooltips.
   - **Compare Snapshots**: Select another snapshot + key column(s) to diff Added / Removed / Modified cells.
   - **Column Stats**: Nulls, distincts, min/max/avg/sum per column.
