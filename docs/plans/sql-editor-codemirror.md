# CodeMirror 6 Intelligent SQL Editor Plan

## Goal
Replace `<textarea>` in Query Console (`App.vue`) and Notebook SQL blocks (`NotebookBlockCard.vue`) with a theme-aware CodeMirror 6 editor (`SqlCodeEditor.vue`).

## Scope
1. **Backend (`dbnote_types`, `dbnote_sql`, `dbnote_api`)**:
   - `POST /api/sql/lint` (syntax diagnostics via `sqlglot`)
   - `POST /api/sql/format` (`sqlglot` pretty formatting)
   - `GET /api/connections/{id}/schema-cache` (databases, tables, columns for autocomplete)
2. **Frontend (`frontend/src/features/editor/`)**:
   - `sqlTheme.ts`: CodeMirror theme + highlight style bound to `--dbn-*` CSS variables (Light/Dark + Gray + Accent).
   - `sqlIntelligence.ts`: Schema-aware autocomplete (databases, tables, columns, `FROM`/`JOIN` alias resolution), statement-at-cursor detection, and smart selection expansion.
   - `SqlCodeEditor.vue`: Reusable CodeMirror 6 component with `Ctrl+Enter` (run statement/selection), `Shift+Alt+F` (format), and live syntax linting.

## Verification
- `python -m compileall ..\dbnote\backend\src`
- `pnpm --dir ..\dbnote\frontend build`
