---
description: UI design system, component standards, and desktop UX guidelines for DBNotebook.
---

# DBNotebook UI & Component Guidelines

## 1. Visual System & Brand Identity
- **Product Name**: Always use **DBNotebook** (never DBX or third-party product names).
- **Theme**: Every component must support **Light & Dark mode**, **Base Gray** (`neutral` / `zinc` / `slate` / `stone`), and **Accent Color**. **Never** hardcode `bg-zinc-*`, `bg-slate-*`, `text-zinc-*`, `text-slate-*`, `border-zinc-*`, or `bg-blue-*` for surfaces, borders, text, or primary buttons—always use `dbn-canvas`, `dbn-rail`, `dbn-panel`, `dbn-elevated`, `dbn-input`, `dbn-border`, `dbn-muted`, `dbn-accent-btn`, and `dbn-accent-active`.
- **Icons**: **Always** use `<AppIcon>` (`frontend/src/components/ui/AppIcon.vue`) for all UI, tab, toolbar, tree, and context-menu icons (never import raw `lucide-vue-next` icons for semantic concepts) so all 5 icon sets (`lucide`, `mdi`, `heroicons`, `fa6-solid`, `solar`) and color themes apply consistently everywhere. Adding a new semantic icon means adding it to `AppIconName` and `ICON_MAP` in `AppIcon.vue` across all 5 sets.
- **Density**: Compact desktop density (`text-xs` / `12px` for trees, tables, toolbars, and form controls; `font-mono` for SQL, column types, and cell values).

## 2. Interaction & Controls
- **Cursor**: All interactive buttons (`button:not(:disabled)`), `[role="button"]`, and `[role="checkbox"]` must use `cursor: pointer` (hand pointer); disabled buttons use `cursor: not-allowed`.
- **Dropdowns & Checkboxes**: Always use `AppSelect` (`frontend/src/components/ui/AppSelect.vue`) and `AppCheckbox` (`frontend/src/components/ui/AppCheckbox.vue`) instead of native `<select>` or `<input type="checkbox">`.
- **Scrollbars**: Keep custom thin dark scrollbars defined globally in `frontend/src/style.css`.
- **Modals**: Fixed header (`flex-shrink-0`), scrollable body (`overflow-y-auto flex-1`), and fixed footer action bar, supporting `Escape` to close.

## 3. Layout & Data Surfaces
- **Shell**: Far-left Activity Rail + collapsible Explorer Sidebar + multi-tab Center Workspace + toggleable right SQL Files panel + bottom Status Bar.
- **Tables & Trees**: Sticky headers (`sticky top-0`), single-line truncated cells, explicit `NULL` styling, and lazy-loaded tree nodes (Connections → Databases → Tables → Columns).
