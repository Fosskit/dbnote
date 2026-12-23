# Context Menus & Quick Search Plan

1. **Reusable Context Menu Component (`AppContextMenu.vue`)**:
   - Floating viewport-clamped menu triggered by `@contextmenu.prevent`, closed on outside click / `Escape`.
   - Context-specific actions across all 4 tree sidebars:
     - **Database Explorer**:
       - Connection: New Query, Refresh Databases, Edit Connection, Duplicate/Delete.
       - Database: New Query in DB, Import Excel, Refresh Tables, Copy Name.
       - Table: Open Table, Generate `SELECT *` Query, View DDL (`SHOW CREATE TABLE`), Copy Table Name / Qualified Name.
       - Column: Copy Column Name, Copy `table.column`.
     - **Queries**: Open Query, Run / Copy SQL, Delete Query.
     - **Notebooks**:
       - Notebook: New Page, Toggle Diary Mode, Delete Notebook.
       - Page: Open Page, Delete Page.
     - **File Explorer**:
       - Root / Folder: New SQL File Here, New Subfolder Here, Attach Folder (root), Detach Folder (attached root), Delete Folder (non-root).
       - File: Open in Editor, Copy Path, Delete File.

2. **Quick Search & Global Content Search (`QuickSearchModal.vue` + backend `/api/search/content`)**:
   - Keyboard shortcuts:
     - `Ctrl+T`: Find Table (across cached schema / connections) -> opens table preview tab.
     - `Ctrl+Q`: Find Query -> opens saved query tab.
     - `Ctrl+N`: Find Notebook / Page -> opens notebook page tab.
     - `Ctrl+F`: Find File -> opens SQL file in editor tab.
     - `Ctrl+Shift+F`: Search inside SQL Files & Saved Queries content (via `GET /api/search/content?q=...`) with line previews.
