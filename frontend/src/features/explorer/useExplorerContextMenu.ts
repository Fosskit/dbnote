import { reactive, type Ref } from "vue";
import type { ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import { confirmAction, promptAction } from "@/composables/useConfirm";
import { connectedConns } from "@/composables/useConnectionState";
import {
  buildCountTemplate,
  buildCreateDatabaseSql,
  buildCreateTableTemplate,
  buildDeleteTemplate,
  buildDropColumnSql,
  buildDropDatabaseSql,
  buildDropTableSql,
  buildDuplicateTableSql,
  buildInsertTemplate,
  buildQualifiedTable,
  buildRedisDelCommand,
  buildRenameTableSql,
  buildSelectDistinctTemplate,
  buildSelectTemplate,
  buildSelectWhereTemplate,
  buildTruncateTableSql,
  buildUpdateTemplate,
} from "@/features/explorer/explorerSqlTemplates";
import {
  api,
  type ConnectionConfig,
  type ConnectionGroup,
  type TableColumnInfo,
  type TaskKind,
} from "@/lib/api";

export interface ExplorerContextMenuDeps {
  getGroups: () => ConnectionGroup[];
  getCopiedTable: () => { connectionId: string; database?: string; tableName: string } | null | undefined;
  expandedGroups: Record<string, boolean>;
  expandedConns: Record<string, boolean>;
  expandedDbs: Record<string, boolean>;
  expandedTables: Record<string, boolean>;
  tablesByDb: Record<string, string[]>;
  showNewGroup: Ref<boolean>;
  visibleDatabasesFor: (conn: ConnectionConfig) => string[];
  loadDatabases: (conn: ConnectionConfig) => Promise<void>;
  loadTables: (connId: string, db: string) => Promise<void>;
  loadTableDetails: (connId: string, db: string, tableName: string) => Promise<void>;
  refreshDatabaseTables: (connId: string, db: string) => Promise<void>;
  getColumnsForTable: (connId: string, db: string | undefined, tbl: string) => Promise<TableColumnInfo[]>;
  toggleDbFilter: (conn: ConnectionConfig) => Promise<void>;
  deleteGroup: (groupId: string) => Promise<void>;
  deleteConnection: (connId: string) => Promise<void>;
  clearConnectionState: (connId: string) => void;
  emitExpanded: () => void;
  ensureSchema: (connId: string, db?: string, refresh?: boolean) => Promise<unknown>;
  executeTreeDdl: (
    conn: ConnectionConfig,
    database: string | undefined,
    sql: string,
    opts: {
      title: string;
      message: string;
      confirmLabel: string;
      risk: "write" | "destructive";
      run: (allowDestructive: boolean) => Promise<void>;
    },
  ) => Promise<void>;
  openProdDdlPrompt: (
    conn: ConnectionConfig,
    database: string | undefined,
    sql: string,
    risk: "write" | "destructive",
    run: (allowDestructive: boolean) => Promise<void>,
  ) => void;
  showStatus: (kind: "success" | "error", text: string) => void;
  onNewConnection: () => void;
  onEditConnection: (conn: ConnectionConfig) => void;
  onDuplicateConnection: (conn: ConnectionConfig) => void;
  onImportExcel: (payload?: { connectionId: string; database: string }) => void;
  onOpenDrivers: () => void;
  onRefresh: () => void;
  onNewQuery: (payload: { connectionId: string; database?: string; sql?: string }) => void;
  onOpenTools: (payload: { kind: TaskKind; title: string; config: Record<string, unknown> }) => void;
  onSelectConnection: (id: string) => void;
  onOpenSessions: () => void;
  onDisconnected: (connectionId: string) => void;
  onPasteTable: (payload: { targetConnectionId: string; targetDatabase?: string }) => void;
  onOpenTable: (payload: { connectionId: string; database?: string; tableName: string }) => void;
  onOpenTableDetails: (payload: {
    connectionId: string;
    database?: string;
    tableName: string;
    subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl";
  }) => void;
  onCopyTable: (payload: { connectionId: string; database?: string; tableName: string }) => void;
}

export function useExplorerContextMenu(deps: ExplorerContextMenuDeps) {
  const ctxMenu = reactive<{
    open: boolean;
    x: number;
    y: number;
    kind: "conn" | "db" | "table" | "column" | "sub" | "group" | "panel" | null;
    conn?: ConnectionConfig;
    database?: string;
    tableName?: string;
    columnName?: string;
    columnDataType?: string;
    columnNullable?: boolean;
    subKind?: "index" | "fk" | "trigger";
    subName?: string;
    group?: ConnectionGroup;
    items: ContextMenuItem[];
  }>({ open: false, x: 0, y: 0, kind: null, items: [] });

  function resetContextTargets() {
    ctxMenu.group = undefined;
    ctxMenu.conn = undefined;
    ctxMenu.database = undefined;
    ctxMenu.tableName = undefined;
    ctxMenu.columnName = undefined;
    ctxMenu.columnDataType = undefined;
    ctxMenu.columnNullable = undefined;
    ctxMenu.subKind = undefined;
    ctxMenu.subName = undefined;
  }

  function openGroupMenu(ev: MouseEvent, group: ConnectionGroup) {
    resetContextTargets();
    ctxMenu.kind = "group";
    ctxMenu.group = group;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    const isExpanded = deps.expandedGroups[group.id] ?? true;
    ctxMenu.items = [
      { id: "panel-new-conn", label: "New Connection", icon: "plus" },
      { id: "rename-group", label: "Rename Group...", icon: "edit" },
      { id: "toggle-group", label: isExpanded ? "Collapse Group" : "Expand Group", icon: "folder" },
      { id: "div-grp", label: "", divider: true },
      { id: "delete-group", label: "Delete Group", icon: "trash", danger: true },
    ];
    ctxMenu.open = true;
  }

  function openPanelMenu(ev: MouseEvent) {
    resetContextTargets();
    ctxMenu.kind = "panel";
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    ctxMenu.items = [
      { id: "panel-new-conn", label: "New Connection", icon: "plus" },
      { id: "panel-new-group", label: "New Connection Group", icon: "folder-plus" },
      { id: "panel-import-excel", label: "Import Excel...", icon: "sql-files" },
      { id: "panel-open-drivers", label: "Driver Manager", icon: "drivers" },
      { id: "div-panel", label: "", divider: true },
      { id: "panel-refresh", label: "Refresh Connections", icon: "refresh" },
      { id: "panel-collapse-all", label: "Collapse All", icon: "folder" },
    ];
    ctxMenu.open = true;
  }

  function openConnMenu(ev: MouseEvent, conn: ConnectionConfig) {
    resetContextTargets();
    ctxMenu.kind = "conn";
    ctxMenu.conn = conn;
    ctxMenu.database = conn.database || undefined;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    const isRedis = conn.driver === "redis";
    const isSqlite = conn.driver === "sqlite";
    const isConnected = !!connectedConns[conn.id];
    const items: ContextMenuItem[] = [];
    if (!isConnected) {
      items.push({ id: "connect-conn", label: "Connect", icon: "play" });
    }
    items.push(
      { id: "new-query", label: isRedis ? "New Redis Command" : "New Query", icon: "query" },
      { id: "refresh-conn", label: isRedis ? "Refresh Keys" : "Refresh Databases", icon: "refresh" },
    );
    if (!isRedis) {
      items.push(
        { id: "refresh-schema", label: "Refresh Schema Cache", icon: "refresh" },
        { id: "filter-dbs", label: "Filter Visible Databases", icon: "filter" },
      );
      if (!isSqlite) {
        items.push({ id: "create-db", label: "Create Database...", icon: "plus" });
      }
      items.push({ id: "backup-server", label: "Backup / Dump Server...", icon: "download" });
    }
    if (deps.visibleDatabasesFor(conn).length > 0) {
      items.push(
        { id: "expand-all-dbs", label: "Expand All Databases", icon: "folder" },
        { id: "collapse-all-dbs", label: "Collapse All Databases", icon: "folder" },
      );
    }
    items.push(
      { id: "div-c1", label: "", divider: true },
      { id: "test-conn", label: "Test Connection", icon: "activity" },
      { id: "open-sessions", label: "Open Active Sessions", icon: "activity" },
      { id: "copy-conn-info", label: "Copy Connection Info", icon: "copy" },
      { id: "dup-conn", label: "Duplicate Connection", icon: "copy" },
      {
        id: "move-group",
        label: "Move to Group",
        icon: "folder",
        children: [
          { id: "move-group:", label: "Ungrouped", checked: !conn.groupId },
          ...deps.getGroups().map((g) => ({
            id: `move-group:${g.id}`,
            label: g.name,
            checked: conn.groupId === g.id,
          })),
        ],
      },
      { id: "edit-conn", label: "Edit Connection", icon: "edit" },
      { id: "div-c2", label: "", divider: true },
    );
    if (isConnected) {
      items.push({ id: "disconnect-conn", label: "Disconnect", icon: "unlink" });
    }
    items.push({ id: "delete-conn", label: "Delete Connection", icon: "trash", danger: true });
    ctxMenu.items = items;
    ctxMenu.open = true;
  }

  function openDbMenu(ev: MouseEvent, conn: ConnectionConfig, db: string) {
    resetContextTargets();
    ctxMenu.kind = "db";
    ctxMenu.conn = conn;
    ctxMenu.database = db;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    if (conn.driver === "redis") {
      ctxMenu.items = [
        { id: "new-query-db", label: "New Redis Command", icon: "query" },
        { id: "refresh-db", label: "Refresh Keys", icon: "refresh" },
        { id: "copy-db", label: "Copy Database Name", icon: "copy" },
      ];
      ctxMenu.open = true;
      return;
    }

    const isSqlite = conn.driver === "sqlite";
    const items: ContextMenuItem[] = [];
    const copiedTable = deps.getCopiedTable();
    if (copiedTable) {
      items.push({
        id: "paste-table",
        label: `Paste Table (${copiedTable.tableName})...`,
        icon: "table",
        shortcut: "Ctrl+V",
      });
    }
    items.push(
      { id: "new-query-db", label: "New Query in Database", icon: "query" },
      { id: "import-excel", label: "Import Excel Here...", icon: "sql-files" },
      { id: "import-sql-db", label: "Import SQL File...", icon: "file" },
      { id: "div-d1", label: "", divider: true },
      { id: "backup-db", label: "Backup Database...", icon: "download" },
      { id: "dump-db", label: "Dump Database (SQL)...", icon: "download" },
      { id: "export-db-tables", label: "Export Tables (CSV/JSON/Excel)...", icon: "download" },
      { id: "transfer-db-tables", label: "Transfer Tables to Another Server...", icon: "database" },
      { id: "div-d2", label: "", divider: true },
    );
    if (!isSqlite) {
      items.push({ id: "create-db", label: "Create Database...", icon: "plus" });
    }
    items.push(
      { id: "new-table-tpl", label: "New Table (SQL Template)", icon: "table" },
      { id: "refresh-db", label: "Refresh Tables", icon: "refresh" },
      { id: "refresh-db-schema", label: "Refresh Schema Cache", icon: "refresh" },
      { id: "collapse-db-tables", label: "Collapse All Tables", icon: "folder" },
      { id: "copy-db", label: "Copy Database Name", icon: "copy" },
    );
    if (!isSqlite) {
      items.push(
        { id: "div-d3", label: "", divider: true },
        { id: "drop-db", label: "Drop Database", icon: "trash", danger: true },
      );
    }
    ctxMenu.items = items;
    ctxMenu.open = true;
  }

  function openTableMenu(ev: MouseEvent, conn: ConnectionConfig, db: string, tbl: string) {
    resetContextTargets();
    ctxMenu.kind = "table";
    ctxMenu.conn = conn;
    ctxMenu.database = db;
    ctxMenu.tableName = tbl;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    if (conn.driver === "redis") {
      ctxMenu.items = [
        { id: "open-table", label: "Open Key", icon: "table" },
        { id: "new-query-db", label: "New Redis Command", icon: "query" },
        { id: "copy-table", label: "Copy Key Name", icon: "copy" },
        { id: "div-r", label: "", divider: true },
        { id: "delete-redis-key", label: "Delete Key", icon: "trash", danger: true },
      ];
      ctxMenu.open = true;
      return;
    }

    ctxMenu.items = [
      { id: "open-table", label: "Open Table Data", icon: "table" },
      {
        id: "view-details-sub",
        label: "View Details",
        icon: "columns",
        children: [
          { id: "detail:columns", label: "Columns", icon: "columns" },
          { id: "detail:indexes", label: "Indexes", icon: "key" },
          { id: "detail:fks", label: "Foreign Keys", icon: "link" },
          { id: "detail:triggers", label: "Triggers", icon: "play" },
          { id: "detail:ddl", label: "DDL", icon: "file" },
        ],
      },
      {
        id: "gen-sql-sub",
        label: "Generate SQL",
        icon: "query",
        children: [
          { id: "sql:select", label: "SELECT * (LIMIT 100)", icon: "query" },
          { id: "sql:select-where", label: "SELECT ... WHERE (Filter)", icon: "filter" },
          { id: "sql:count", label: "SELECT COUNT(*)", icon: "query" },
          { id: "sql:insert", label: "INSERT Template", icon: "plus" },
          { id: "sql:update", label: "UPDATE Template", icon: "edit" },
          { id: "sql:delete", label: "DELETE Template", icon: "trash" },
          { id: "div-sql", label: "", divider: true },
          { id: "sql:ddl", label: "Open DDL in Query Tab", icon: "file" },
        ],
      },
      {
        id: "copy-sub",
        label: "Copy",
        icon: "copy",
        children: [
          { id: "copy-table-data", label: "Copy Table Data", icon: "table", shortcut: "Ctrl+C" },
          { id: "copy-table", label: "Copy Table Name", icon: "copy" },
          { id: "copy-fq-table", label: "Copy Qualified Name (db.table)", icon: "copy" },
          { id: "copy-col-list", label: "Copy Column List", icon: "columns" },
          { id: "copy-ddl", label: "Copy DDL", icon: "copy" },
        ],
      },
      { id: "div-t1", label: "", divider: true },
      { id: "export-table", label: "Export Table...", icon: "download" },
      { id: "dump-table", label: "Dump Table (SQL)...", icon: "download" },
      { id: "transfer-table", label: "Transfer Table...", icon: "database" },
      { id: "div-t2", label: "", divider: true },
      { id: "refresh-table-struct", label: "Refresh Table Structure", icon: "refresh" },
      {
        id: "dup-table-sub",
        label: "Duplicate Table",
        icon: "copy",
        children: [
          { id: "dup-table-schema", label: "Schema Only...", icon: "columns" },
          { id: "dup-table-data", label: "Schema + Data...", icon: "table" },
        ],
      },
      { id: "rename-table", label: "Rename Table...", icon: "edit" },
      { id: "truncate-table", label: "Truncate Table", icon: "trash", danger: true },
      { id: "drop-table", label: "Drop Table", icon: "trash", danger: true },
    ];
    ctxMenu.open = true;
  }

  function openColumnMenu(
    ev: MouseEvent,
    conn: ConnectionConfig,
    db: string,
    tbl: string,
    payload: { column: string; dataType?: string; nullable?: boolean },
  ) {
    resetContextTargets();
    ctxMenu.kind = "column";
    ctxMenu.conn = conn;
    ctxMenu.database = db;
    ctxMenu.tableName = tbl;
    ctxMenu.columnName = payload.column;
    ctxMenu.columnDataType = payload.dataType;
    ctxMenu.columnNullable = payload.nullable;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    const items: ContextMenuItem[] = [
      { id: "copy-col", label: "Copy Column Name", icon: "copy" },
      { id: "copy-tbl-col", label: "Copy table.column", icon: "copy" },
    ];
    if (payload.dataType) {
      items.push({ id: "copy-col-def", label: "Copy Definition", icon: "copy" });
    }
    items.push(
      { id: "div-col1", label: "", divider: true },
      { id: "select-distinct-col", label: `SELECT DISTINCT ${payload.column}`, icon: "query" },
      { id: "div-col2", label: "", divider: true },
      { id: "drop-col", label: "Drop Column", icon: "trash", danger: true },
    );
    ctxMenu.items = items;
    ctxMenu.open = true;
  }

  function openSubObjectMenu(
    ev: MouseEvent,
    conn: ConnectionConfig,
    db: string,
    tbl: string,
    subKind: "index" | "fk" | "trigger",
    subName: string,
  ) {
    resetContextTargets();
    ctxMenu.kind = "sub";
    ctxMenu.conn = conn;
    ctxMenu.database = db;
    ctxMenu.tableName = tbl;
    ctxMenu.subKind = subKind;
    ctxMenu.subName = subName;
    ctxMenu.x = ev.clientX;
    ctxMenu.y = ev.clientY;
    const dropLabel = subKind === "index" ? "Drop Index" : subKind === "fk" ? "Drop Foreign Key" : "Drop Trigger";
    ctxMenu.items = [
      { id: "copy-sub-name", label: "Copy Name", icon: "copy" },
      { id: "open-sub-details", label: "Open in Table Details", icon: "columns" },
      { id: "div-sub", label: "", divider: true },
      { id: "drop-sub", label: dropLabel, icon: "trash", danger: true },
    ];
    ctxMenu.open = true;
  }

  async function handlePanelAction(id: string): Promise<boolean> {
    if (id === "panel-new-conn") deps.onNewConnection();
    else if (id === "panel-new-group") deps.showNewGroup.value = true;
    else if (id === "panel-import-excel") deps.onImportExcel();
    else if (id === "panel-open-drivers") deps.onOpenDrivers();
    else if (id === "panel-refresh") deps.onRefresh();
    else if (id === "panel-collapse-all") {
      for (const k of Object.keys(deps.expandedConns)) deps.expandedConns[k] = false;
      for (const k of Object.keys(deps.expandedDbs)) deps.expandedDbs[k] = false;
      for (const k of Object.keys(deps.expandedTables)) deps.expandedTables[k] = false;
      deps.emitExpanded();
    } else {
      return false;
    }
    return true;
  }

  async function handleGroupAction(id: string): Promise<boolean> {
    if (!ctxMenu.group) return false;
    if (id === "rename-group") {
      const nextName = await promptAction({
        title: "Rename Connection Group",
        initialValue: ctxMenu.group.name,
        placeholder: "Group name...",
        confirmLabel: "Rename",
      });
      if (!nextName || nextName === ctxMenu.group.name) return true;
      try {
        await api.saveGroup({ ...ctxMenu.group, name: nextName });
        deps.onRefresh();
        deps.showStatus("success", `Renamed group to "${nextName}"`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
      return true;
    }
    if (id === "toggle-group") {
      deps.expandedGroups[ctxMenu.group.id] = !(deps.expandedGroups[ctxMenu.group.id] ?? true);
      return true;
    }
    if (id === "delete-group") {
      await deps.deleteGroup(ctxMenu.group.id);
      return true;
    }
    return false;
  }

  async function createDatabaseOnConnection(conn: ConnectionConfig) {
    const newDbName = await promptAction({
      title: "Create Database",
      message: `Create a new database on "${conn.name}":`,
      placeholder: "database_name",
      confirmLabel: "Create",
    });
    if (!newDbName) return;
    const sql = buildCreateDatabaseSql(newDbName, conn.driver);
    const runCreate = async (allowDestructive: boolean) => {
      await api.executeQuery(conn.id, sql, allowDestructive, undefined);
      await deps.loadDatabases(conn);
      deps.showStatus("success", `Created database "${newDbName}"`);
    };
    if (conn.environment === "prod") {
      deps.openProdDdlPrompt(conn, undefined, sql, "write", runCreate);
    } else {
      try {
        await runCreate(false);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    }
  }

  async function handleConnAction(id: string, conn: ConnectionConfig, db?: string): Promise<boolean> {
    if (id === "connect-conn") {
      deps.expandedConns[conn.id] = true;
      deps.emitExpanded();
      await deps.loadDatabases(conn);
    } else if (id === "new-query") {
      deps.onNewQuery({ connectionId: conn.id, database: db });
    } else if (id === "refresh-conn") {
      await deps.loadDatabases(conn);
    } else if (id === "refresh-schema") {
      try {
        await deps.ensureSchema(conn.id, db, true);
        deps.showStatus("success", `Refreshed schema cache for ${conn.name}`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "filter-dbs") {
      await deps.toggleDbFilter(conn);
    } else if (id === "create-db" && ctxMenu.kind === "conn") {
      await createDatabaseOnConnection(conn);
    } else if (id === "backup-server") {
      deps.onOpenTools({ kind: "backup", title: `Backup ${conn.name}`, config: { connectionId: conn.id } });
    } else if (id === "expand-all-dbs") {
      deps.expandedConns[conn.id] = true;
      const dbs = deps.visibleDatabasesFor(conn);
      for (const d of dbs) {
        deps.expandedDbs[`${conn.id}:${d}`] = true;
        if (!deps.tablesByDb[`${conn.id}:${d}`]) {
          void deps.loadTables(conn.id, d);
        }
      }
      deps.emitExpanded();
    } else if (id === "collapse-all-dbs") {
      for (const d of deps.visibleDatabasesFor(conn)) {
        delete deps.expandedDbs[`${conn.id}:${d}`];
      }
      deps.emitExpanded();
    } else if (id === "open-sessions") {
      deps.onSelectConnection(conn.id);
      deps.onOpenSessions();
    } else if (id === "copy-conn-info") {
      const info =
        conn.driver === "sqlite"
          ? conn.databasePath || conn.name
          : `${conn.host || "localhost"}${conn.port ? `:${conn.port}` : ""}${conn.database ? `/${conn.database}` : ""}`;
      await navigator.clipboard?.writeText(info).catch(() => undefined);
      deps.showStatus("success", `Copied connection info for ${conn.name}`);
    } else if (id === "test-conn") {
      try {
        const res = await api.testConnection(conn);
        deps.showStatus(
          res.ok ? "success" : "error",
          res.ok ? `${conn.name}: ${res.message} (${res.latencyMs} ms)` : `${conn.name}: ${res.message}`,
        );
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "dup-conn") {
      deps.onDuplicateConnection(conn);
    } else if (id.startsWith("move-group:")) {
      const nextGroupId = id.slice("move-group:".length) || null;
      try {
        await api.saveConnection({ ...conn, groupId: nextGroupId });
        deps.onRefresh();
        deps.showStatus("success", `Moved "${conn.name}"`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "edit-conn") {
      deps.onEditConnection(conn);
    } else if (id === "disconnect-conn") {
      try {
        const res = await api.disconnectConnection(conn.id);
        deps.clearConnectionState(conn.id);
        deps.onDisconnected(conn.id);
        deps.showStatus("success", `Disconnected ${conn.name} (${res.cancelledQueries} cancelled)`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "delete-conn") {
      await deps.deleteConnection(conn.id);
    } else {
      return false;
    }
    return true;
  }

  async function handleDbAction(id: string, conn: ConnectionConfig, db: string): Promise<boolean> {
    if (id === "new-query-db") {
      deps.onNewQuery({ connectionId: conn.id, database: db });
    } else if (id === "paste-table") {
      deps.onPasteTable({ targetConnectionId: conn.id, targetDatabase: db });
    } else if (id === "import-excel") {
      deps.onImportExcel({ connectionId: conn.id, database: db });
    } else if (id === "import-sql-db") {
      deps.onOpenTools({
        kind: "import",
        title: `Import SQL -> ${db}`,
        config: { importMode: "sql", targetConnectionId: conn.id, targetDatabase: db },
      });
    } else if (id === "backup-db") {
      deps.onOpenTools({ kind: "backup", title: `Backup ${db}`, config: { connectionId: conn.id, database: db } });
    } else if (id === "dump-db") {
      deps.onOpenTools({ kind: "dump", title: `Dump ${db}`, config: { connectionId: conn.id, database: db } });
    } else if (id === "export-db-tables") {
      deps.onOpenTools({ kind: "export", title: `Export from ${db}`, config: { connectionId: conn.id, database: db } });
    } else if (id === "transfer-db-tables") {
      deps.onOpenTools({
        kind: "transfer",
        title: `Transfer from ${db}`,
        config: { sourceConnectionId: conn.id, sourceDatabase: db },
      });
    } else if (id === "create-db") {
      await createDatabaseOnConnection(conn);
    } else if (id === "new-table-tpl") {
      deps.onNewQuery({ connectionId: conn.id, database: db, sql: buildCreateTableTemplate(db, conn.driver) });
    } else if (id === "refresh-db") {
      await deps.refreshDatabaseTables(conn.id, db);
    } else if (id === "refresh-db-schema") {
      try {
        await deps.ensureSchema(conn.id, db, true);
        deps.showStatus("success", `Refreshed schema cache for ${db}`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "collapse-db-tables") {
      const prefix = `${conn.id}:${db}:`;
      for (const k of Object.keys(deps.expandedTables)) {
        if (k.startsWith(prefix)) delete deps.expandedTables[k];
      }
    } else if (id === "copy-db") {
      await navigator.clipboard?.writeText(db).catch(() => undefined);
    } else if (id === "drop-db") {
      const sql = buildDropDatabaseSql(db, conn.driver);
      await deps.executeTreeDdl(conn, undefined, sql, {
        title: "Drop Database",
        message: `Drop database "${db}" on "${conn.name}"? All tables and data inside will be permanently lost.`,
        confirmLabel: "Drop Database",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.executeQuery(conn.id, sql, allowDestructive, undefined);
          const key = `${conn.id}:${db}`;
          delete deps.expandedDbs[key];
          delete deps.tablesByDb[key];
          deps.emitExpanded();
          await deps.loadDatabases(conn);
          deps.showStatus("success", `Dropped database "${db}"`);
        },
      });
    } else {
      return false;
    }
    return true;
  }

  async function handleTableAction(
    id: string,
    conn: ConnectionConfig,
    db: string | undefined,
    tbl: string,
  ): Promise<boolean> {
    if (id === "open-table") {
      deps.onOpenTable({ connectionId: conn.id, database: db, tableName: tbl });
    } else if (id.startsWith("detail:")) {
      const subTab = id.slice("detail:".length) as "columns" | "indexes" | "fks" | "triggers" | "ddl";
      deps.onOpenTableDetails({ connectionId: conn.id, database: db, tableName: tbl, subTab });
    } else if (id.startsWith("sql:")) {
      const kind = id.slice("sql:".length);
      if (kind === "select") {
        deps.onNewQuery({ connectionId: conn.id, database: db, sql: buildSelectTemplate(db, tbl, conn.driver) });
      } else if (kind === "select-where") {
        deps.onNewQuery({
          connectionId: conn.id,
          database: db,
          sql: buildSelectWhereTemplate(db, tbl, conn.driver, await deps.getColumnsForTable(conn.id, db, tbl)),
        });
      } else if (kind === "count") {
        deps.onNewQuery({ connectionId: conn.id, database: db, sql: buildCountTemplate(db, tbl, conn.driver) });
      } else if (kind === "insert") {
        deps.onNewQuery({
          connectionId: conn.id,
          database: db,
          sql: buildInsertTemplate(db, tbl, conn.driver, await deps.getColumnsForTable(conn.id, db, tbl)),
        });
      } else if (kind === "update") {
        deps.onNewQuery({
          connectionId: conn.id,
          database: db,
          sql: buildUpdateTemplate(db, tbl, conn.driver, await deps.getColumnsForTable(conn.id, db, tbl)),
        });
      } else if (kind === "delete") {
        deps.onNewQuery({
          connectionId: conn.id,
          database: db,
          sql: buildDeleteTemplate(db, tbl, conn.driver, await deps.getColumnsForTable(conn.id, db, tbl)),
        });
      } else if (kind === "ddl") {
        try {
          const res = await api.getDdl(conn.id, tbl, db);
          deps.onNewQuery({ connectionId: conn.id, database: db, sql: `${res.ddl || "-- No DDL returned"}\n` });
        } catch (err) {
          deps.showStatus("error", err instanceof Error ? err.message : String(err));
        }
      }
    } else if (id === "copy-table-data") {
      deps.onCopyTable({ connectionId: conn.id, database: db, tableName: tbl });
    } else if (id === "copy-table") {
      await navigator.clipboard?.writeText(tbl).catch(() => undefined);
    } else if (id === "copy-fq-table") {
      await navigator.clipboard?.writeText(db ? `${db}.${tbl}` : tbl).catch(() => undefined);
    } else if (id === "copy-col-list") {
      const cols = await deps.getColumnsForTable(conn.id, db, tbl);
      if (cols.length > 0) {
        await navigator.clipboard?.writeText(cols.map((c) => c.name).join(", ")).catch(() => undefined);
        deps.showStatus("success", `Copied ${cols.length} column name(s)`);
      } else {
        deps.showStatus("error", `No columns found for "${tbl}"`);
      }
    } else if (id === "copy-ddl") {
      try {
        const res = await api.getDdl(conn.id, tbl, db);
        await navigator.clipboard?.writeText(res.ddl || "").catch(() => undefined);
        deps.showStatus("success", `Copied DDL for "${tbl}"`);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
      }
    } else if (id === "export-table") {
      const fq = buildQualifiedTable(db, tbl, conn.driver);
      deps.onOpenTools({
        kind: "export",
        title: `Export ${tbl}`,
        config: { connectionId: conn.id, database: db, tables: [tbl], sql: `SELECT * FROM ${fq}` },
      });
    } else if (id === "dump-table") {
      deps.onOpenTools({ kind: "dump", title: `Dump ${tbl}`, config: { connectionId: conn.id, database: db, tables: [tbl] } });
    } else if (id === "transfer-table") {
      deps.onOpenTools({
        kind: "transfer",
        title: `Transfer ${tbl}`,
        config: { sourceConnectionId: conn.id, sourceDatabase: db, tables: [tbl] },
      });
    } else if (id === "refresh-table-struct" && db) {
      await deps.loadTableDetails(conn.id, db, tbl);
      deps.showStatus("success", `Refreshed structure for "${tbl}"`);
    } else if ((id === "dup-table-schema" || id === "dup-table-data") && db) {
      const includeData = id === "dup-table-data";
      const nextName = await promptAction({
        title: includeData ? "Duplicate Table (Schema + Data)" : "Duplicate Table (Schema Only)",
        message: `Create a copy of "${tbl}" named:`,
        initialValue: `${tbl}_copy`,
        placeholder: "new_table_name",
        confirmLabel: "Duplicate",
      });
      if (!nextName || nextName === tbl) return true;
      const sql = buildDuplicateTableSql(db, tbl, nextName, conn.driver, includeData);
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Duplicate Table",
        message: `Create table "${nextName}" from "${tbl}"${includeData ? " including data" : " (schema only)"}?`,
        confirmLabel: "Duplicate",
        risk: "write",
        run: async (allowDestructive) => {
          if (conn.driver === "clickhouse" && includeData) {
            const stmts = sql.split("\n").map((s) => s.trim()).filter(Boolean);
            for (const stmt of stmts) {
              await api.executeQuery(conn.id, stmt, allowDestructive, db);
            }
          } else {
            await api.executeQuery(conn.id, sql, allowDestructive, db);
          }
          await deps.refreshDatabaseTables(conn.id, db);
          deps.showStatus("success", `Duplicated "${tbl}" as "${nextName}"`);
        },
      });
    } else if (id === "rename-table" && db) {
      const nextName = await promptAction({
        title: "Rename Table",
        message: `Rename "${tbl}" to:`,
        initialValue: tbl,
        placeholder: "new_table_name",
        confirmLabel: "Rename",
      });
      if (!nextName || nextName === tbl) return true;
      const sql = buildRenameTableSql(db, tbl, nextName, conn.driver);
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Rename Table",
        message: `Rename table "${tbl}" to "${nextName}"?`,
        confirmLabel: "Rename",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.executeQuery(conn.id, sql, allowDestructive, db);
          await deps.refreshDatabaseTables(conn.id, db);
          deps.showStatus("success", `Renamed "${tbl}" to "${nextName}"`);
        },
      });
    } else if (id === "truncate-table") {
      const sql = buildTruncateTableSql(db, tbl, conn.driver);
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Truncate Table",
        message: `Remove all rows from "${tbl}"? This cannot be undone.`,
        confirmLabel: "Truncate",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.executeQuery(conn.id, sql, allowDestructive, db);
          deps.showStatus("success", `Truncated table "${tbl}"`);
        },
      });
    } else if (id === "drop-table" && db) {
      const sql = buildDropTableSql(db, tbl, conn.driver);
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Drop Table",
        message: `Drop table "${tbl}" and all its data? This cannot be undone.`,
        confirmLabel: "Drop Table",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.executeQuery(conn.id, sql, allowDestructive, db);
          await deps.refreshDatabaseTables(conn.id, db);
          deps.showStatus("success", `Dropped table "${tbl}"`);
        },
      });
    } else if (id === "delete-redis-key" && db) {
      let sql: string;
      try {
        sql = buildRedisDelCommand(tbl);
      } catch (err) {
        deps.showStatus("error", err instanceof Error ? err.message : String(err));
        return true;
      }
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Delete Redis Key",
        message: `Delete key "${tbl}"? This cannot be undone.`,
        confirmLabel: "Delete",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.executeQuery(conn.id, sql, allowDestructive, db);
          await deps.refreshDatabaseTables(conn.id, db);
          deps.showStatus("success", `Deleted key "${tbl}"`);
        },
      });
    } else {
      return false;
    }
    return true;
  }

  async function handleColumnAndSubAction(
    id: string,
    conn: ConnectionConfig,
    db: string | undefined,
    tbl: string,
  ): Promise<boolean> {
    const col = ctxMenu.columnName;
    if (id === "copy-col" && col) {
      await navigator.clipboard?.writeText(col).catch(() => undefined);
    } else if (id === "copy-tbl-col" && col) {
      await navigator.clipboard?.writeText(`${tbl}.${col}`).catch(() => undefined);
    } else if (id === "copy-col-def" && col) {
      const def = `${col} ${ctxMenu.columnDataType ?? ""}${ctxMenu.columnNullable === false ? " NOT NULL" : ""}`.trim();
      await navigator.clipboard?.writeText(def).catch(() => undefined);
    } else if (id === "select-distinct-col" && col) {
      deps.onNewQuery({
        connectionId: conn.id,
        database: db,
        sql: buildSelectDistinctTemplate(db, tbl, col, conn.driver),
      });
    } else if (id === "drop-col" && col && db) {
      const sql = buildDropColumnSql(db, tbl, col, conn.driver);
      await deps.executeTreeDdl(conn, db, sql, {
        title: "Drop Column",
        message: `Drop column "${col}" from table "${tbl}"? This cannot be undone.`,
        confirmLabel: "Drop Column",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.alterTable(conn.id, tbl, {
            action: "drop_column",
            columnName: col,
            database: db,
            allowDestructive: allowDestructive || undefined,
          });
          await deps.loadTableDetails(conn.id, db, tbl);
          deps.showStatus("success", `Dropped column "${col}"`);
        },
      });
    } else if (id === "copy-sub-name" && ctxMenu.subName) {
      await navigator.clipboard?.writeText(ctxMenu.subName).catch(() => undefined);
    } else if (id === "open-sub-details" && ctxMenu.subKind) {
      const subTab = ctxMenu.subKind === "index" ? "indexes" : ctxMenu.subKind === "fk" ? "fks" : "triggers";
      deps.onOpenTableDetails({ connectionId: conn.id, database: db, tableName: tbl, subTab });
    } else if (id === "drop-sub" && db && ctxMenu.subKind && ctxMenu.subName) {
      const subKind = ctxMenu.subKind;
      const subName = ctxMenu.subName;
      const meta =
        subKind === "index"
          ? { title: "Drop Index", noun: "index", action: "drop_index" as const, field: "indexName" }
          : subKind === "fk"
            ? { title: "Drop Foreign Key", noun: "foreign key", action: "drop_fk" as const, field: "fkName" }
            : { title: "Drop Trigger", noun: "trigger", action: "drop_trigger" as const, field: "triggerName" };
      await deps.executeTreeDdl(conn, db, `${meta.title.toUpperCase()} ${subName} ON ${tbl}`, {
        title: meta.title,
        message: `Drop ${meta.noun} "${subName}" from table "${tbl}"? This cannot be undone.`,
        confirmLabel: "Drop",
        risk: "destructive",
        run: async (allowDestructive) => {
          await api.alterTable(conn.id, tbl, {
            action: meta.action,
            [meta.field]: subName,
            database: db,
            allowDestructive: allowDestructive || undefined,
          });
          await deps.loadTableDetails(conn.id, db, tbl);
          deps.showStatus("success", `Dropped ${meta.noun} "${subName}"`);
        },
      });
    } else {
      return false;
    }
    return true;
  }

  async function onSelectContext(id: string) {
    if (await handlePanelAction(id)) return;
    if (await handleGroupAction(id)) return;
    const conn = ctxMenu.conn;
    const db = ctxMenu.database;
    const tbl = ctxMenu.tableName;
    if (!conn) return;
    if (await handleConnAction(id, conn, db)) return;
    if (db && (await handleDbAction(id, conn, db))) return;
    if (tbl && (await handleTableAction(id, conn, db, tbl))) return;
    if (tbl) await handleColumnAndSubAction(id, conn, db, tbl);
  }

  return {
    ctxMenu,
    openGroupMenu,
    openPanelMenu,
    openConnMenu,
    openDbMenu,
    openTableMenu,
    openColumnMenu,
    openSubObjectMenu,
    onSelectContext,
  };
}
