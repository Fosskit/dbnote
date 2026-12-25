<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ChevronDown, ChevronRight, X } from "lucide-vue-next";
import { api, type ConnectionConfig, type ConnectionGroup, type TableColumnInfo, type TableDetails, type TaskKind } from "@/lib/api";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import ProdConfirmDialog from "@/features/connections/ProdConfirmDialog.vue";
import ExplorerConnectionNode from "@/features/explorer/ExplorerConnectionNode.vue";
import {
  buildCountTemplate,
  buildCreateDatabaseSql,
  buildCreateTableTemplate,
  buildDeleteTemplate,
  buildDropColumnSql,
  buildDropDatabaseSql,
  buildDropTableSql,
  buildInsertTemplate,
  buildQualifiedTable,
  buildRenameTableSql,
  buildSelectDistinctTemplate,
  buildSelectTemplate,
  buildTruncateTableSql,
  buildUpdateTemplate,
} from "@/features/explorer/explorerSqlTemplates";
import { useSchemaCache } from "@/features/editor/useSchemaCache";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction, promptAction } from "@/composables/useConfirm";
import { connectedConns, markConnected, markDisconnected } from "@/composables/useConnectionState";

const props = defineProps<{
  groups: ConnectionGroup[];
  connections: ConnectionConfig[];
  activeConnectionId: string;
  activeTable?: { connectionId: string; database?: string; tableName: string } | null;
  copiedTable?: { connectionId: string; database?: string; tableName: string } | null;
}>();

const emit = defineEmits<{
  (e: "select-connection", id: string): void;
  (e: "new-connection"): void;
  (e: "edit-connection", conn: ConnectionConfig): void;
  (e: "duplicate-connection", conn: ConnectionConfig): void;
  (e: "open-tools", payload: { kind: TaskKind; title: string; config: Record<string, unknown> }): void;
  (e: "open-drivers"): void;
  (e: "import-excel", payload?: { connectionId: string; database: string }): void;
  (e: "new-query", payload: { connectionId: string; database?: string; sql?: string }): void;
  (e: "open-table", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "open-table-details", payload: { connectionId: string; database?: string; tableName: string; subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl" }): void;
  (e: "copy-table", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "paste-table", payload: { targetConnectionId: string; targetDatabase?: string }): void;
  (e: "expanded-change", payload: { conns: string[]; dbs: string[] }): void;
  (e: "disconnected", connectionId: string): void;
  (e: "refresh"): void;
}>();

const selectedExplorerNode = ref<
  | { kind: "db"; connectionId: string; database: string }
  | { kind: "table"; connectionId: string; database: string; tableName: string }
  | null
>(null);

const treeContainerRef = ref<HTMLElement | null>(null);

function isTableActive(connectionId: string, database: string, tableName: string): boolean {
  if (
    selectedExplorerNode.value?.kind === "table" &&
    selectedExplorerNode.value.connectionId === connectionId &&
    selectedExplorerNode.value.database === database &&
    selectedExplorerNode.value.tableName === tableName
  ) {
    return true;
  }
  return (
    !!props.activeTable &&
    props.activeTable.connectionId === connectionId &&
    (props.activeTable.database ?? "") === (database ?? "") &&
    props.activeTable.tableName === tableName
  );
}

watch(
  () => props.activeTable,
  () => {
    void nextTick(() => {
      treeContainerRef.value?.querySelector<HTMLElement>('[data-nav-active="true"]')?.scrollIntoView({ block: "nearest" });
    });
  },
);

function handleExplorerKeydown(ev: KeyboardEvent) {
  handleListKeydown(ev, treeContainerRef.value);
  if (!(ev.ctrlKey || ev.metaKey) || ev.altKey || ev.shiftKey) return;
  const k = ev.key.toLowerCase();
  if (k === "c" && selectedExplorerNode.value?.kind === "table") {
    ev.preventDefault();
    emit("copy-table", {
      connectionId: selectedExplorerNode.value.connectionId,
      database: selectedExplorerNode.value.database,
      tableName: selectedExplorerNode.value.tableName,
    });
  } else if (k === "v" && props.copiedTable && selectedExplorerNode.value) {
    ev.preventDefault();
    emit("paste-table", {
      targetConnectionId: selectedExplorerNode.value.connectionId,
      targetDatabase: selectedExplorerNode.value.database,
    });
  }
}

const search = ref("");
const newGroupName = ref("");
const showNewGroup = ref(false);
const expandedGroups = reactive<Record<string, boolean>>({});
const expandedConns = reactive<Record<string, boolean>>({});
const expandedDbs = reactive<Record<string, boolean>>({});
const expandedTables = reactive<Record<string, boolean>>({});
const databasesByConn = reactive<Record<string, string[]>>({});
const tablesByDb = reactive<Record<string, string[]>>({});
const columnsByTable = reactive<Record<string, TableColumnInfo[]>>({});
const tableDetailsByKey = reactive<Record<string, TableDetails>>({});
const loadingTableDetails = reactive<Record<string, boolean>>({});
const tableDetailsError = reactive<Record<string, string>>({});
const loadingConn = reactive<Record<string, boolean>>({});
const loadingDb = reactive<Record<string, boolean>>({});
const connError = reactive<Record<string, string>>({});
const dbFilterConnId = ref<string | null>(null);
const { seedDatabases, seedTables, seedColumns, ensureSchema } = useSchemaCache();

const statusBanner = ref<{ kind: "success" | "error"; text: string } | null>(null);
let statusTimer: ReturnType<typeof setTimeout> | null = null;

function showStatus(kind: "success" | "error", text: string) {
  statusBanner.value = { kind, text };
  if (statusTimer) clearTimeout(statusTimer);
  statusTimer = setTimeout(() => {
    statusBanner.value = null;
    statusTimer = null;
  }, 4000);
}

onBeforeUnmount(() => {
  if (statusTimer) clearTimeout(statusTimer);
});

const prodDdlConfirm = reactive<{
  open: boolean;
  conn: ConnectionConfig | null;
  database?: string;
  sql: string;
  risk: "write" | "destructive";
  action: ((allowDestructive: boolean) => Promise<void>) | null;
}>({ open: false, conn: null, sql: "", risk: "write", action: null });

async function executeTreeDdl(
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
) {
  if (conn.environment === "prod") {
    prodDdlConfirm.conn = conn;
    prodDdlConfirm.database = database;
    prodDdlConfirm.sql = sql;
    prodDdlConfirm.risk = opts.risk;
    prodDdlConfirm.action = opts.run;
    prodDdlConfirm.open = true;
    return;
  }
  const ok = await confirmAction({
    title: opts.title,
    message: opts.message,
    confirmLabel: opts.confirmLabel,
    danger: opts.risk === "destructive",
  });
  if (!ok) return;
  try {
    await opts.run(false);
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
}

async function onProdDdlConfirmed(allowDestructive: boolean) {
  const fn = prodDdlConfirm.action;
  prodDdlConfirm.open = false;
  prodDdlConfirm.action = null;
  if (!fn) return;
  try {
    await fn(allowDestructive);
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
}

function clearPrefixedKeys(map: Record<string, unknown>, prefix: string) {
  for (const key of Object.keys(map)) {
    if (key.startsWith(prefix)) delete map[key];
  }
}

function clearConnectionState(connId: string) {
  markDisconnected(connId);
  expandedConns[connId] = false;
  connError[connId] = "";
  if (dbFilterConnId.value === connId) dbFilterConnId.value = null;
  delete databasesByConn[connId];
  const prefix = `${connId}:`;
  clearPrefixedKeys(expandedDbs, prefix);
  clearPrefixedKeys(loadingDb, prefix);
  clearPrefixedKeys(tablesByDb, prefix);
  clearPrefixedKeys(expandedTables, prefix);
  clearPrefixedKeys(loadingTableDetails, prefix);
  clearPrefixedKeys(tableDetailsError, prefix);
  clearPrefixedKeys(tableDetailsByKey, prefix);
  clearPrefixedKeys(columnsByTable, prefix);
  emitExpanded();
}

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
  const isExpanded = expandedGroups[group.id] ?? true;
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
  }
  items.push(
    { id: "div-c1", label: "", divider: true },
    { id: "test-conn", label: "Test Connection", icon: "activity" },
    { id: "dup-conn", label: "Duplicate Connection", icon: "copy" },
    {
      id: "move-group",
      label: "Move to Group",
      icon: "folder",
      children: [
        { id: "move-group:", label: "Ungrouped", checked: !conn.groupId },
        ...props.groups.map((g) => ({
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
  if (props.copiedTable) {
    items.push({
      id: "paste-table",
      label: `Paste Table (${props.copiedTable.tableName})...`,
      icon: "table",
      shortcut: "Ctrl+V",
    });
  }
  items.push(
    { id: "new-query-db", label: "New Query in Database", icon: "query" },
    { id: "import-excel", label: "Import Excel Here...", icon: "sql-files" },
    { id: "div-d1", label: "", divider: true },
    { id: "backup-db", label: "Backup / Dump Database...", icon: "download" },
    { id: "export-multi", label: "Export Multiple Tables...", icon: "database" },
    { id: "div-d2", label: "", divider: true },
  );
  if (!isSqlite) {
    items.push({ id: "create-db", label: "Create Database...", icon: "plus" });
  }
  items.push(
    { id: "new-table-tpl", label: "New Table (SQL Template)", icon: "table" },
    { id: "refresh-db", label: "Refresh Tables", icon: "refresh" },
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
        { id: "copy-ddl", label: "Copy DDL", icon: "copy" },
      ],
    },
    { id: "div-t1", label: "", divider: true },
    { id: "export-table", label: "Export Table...", icon: "download" },
    { id: "div-t2", label: "", divider: true },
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

async function getColumnsForTable(connId: string, db: string | undefined, tbl: string): Promise<TableColumnInfo[]> {
  const key = `${connId}:${db ?? ""}:${tbl}`;
  const existing = columnsByTable[key] ?? tableDetailsByKey[key]?.columns;
  if (existing && existing.length > 0) return existing;
  try {
    return await api.listColumns(connId, tbl, db);
  } catch {
    return [];
  }
}

async function refreshDatabaseTables(connId: string, db: string) {
  expandedDbs[`${connId}:${db}`] = true;
  await loadTables(connId, db);
  emitExpanded();
}

async function toggleDbFilter(conn: ConnectionConfig) {
  if (!databasesByConn[conn.id]) {
    await loadDatabases(conn);
  }
  dbFilterConnId.value = dbFilterConnId.value === conn.id ? null : conn.id;
}

async function handlePanelAction(id: string): Promise<boolean> {
  if (id === "panel-new-conn") emit("new-connection");
  else if (id === "panel-new-group") showNewGroup.value = true;
  else if (id === "panel-import-excel") emit("import-excel");
  else if (id === "panel-open-drivers") emit("open-drivers");
  else if (id === "panel-refresh") emit("refresh");
  else if (id === "panel-collapse-all") {
    for (const k of Object.keys(expandedConns)) expandedConns[k] = false;
    for (const k of Object.keys(expandedDbs)) expandedDbs[k] = false;
    for (const k of Object.keys(expandedTables)) expandedTables[k] = false;
    emitExpanded();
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
      emit("refresh");
      showStatus("success", `Renamed group to "${nextName}"`);
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
    return true;
  }
  if (id === "toggle-group") {
    expandedGroups[ctxMenu.group.id] = !(expandedGroups[ctxMenu.group.id] ?? true);
    return true;
  }
  if (id === "delete-group") {
    await deleteGroup(ctxMenu.group.id);
    return true;
  }
  return false;
}

async function handleConnAction(id: string, conn: ConnectionConfig, db?: string): Promise<boolean> {
  if (id === "connect-conn") {
    expandedConns[conn.id] = true;
    emitExpanded();
    await loadDatabases(conn);
  } else if (id === "new-query") {
    emit("new-query", { connectionId: conn.id, database: db });
  } else if (id === "refresh-conn") {
    await loadDatabases(conn);
  } else if (id === "refresh-schema") {
    try {
      await ensureSchema(conn.id, db, true);
      showStatus("success", `Refreshed schema cache for ${conn.name}`);
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
  } else if (id === "filter-dbs") {
    await toggleDbFilter(conn);
  } else if (id === "test-conn") {
    try {
      const res = await api.testConnection(conn);
      showStatus(
        res.ok ? "success" : "error",
        res.ok ? `${conn.name}: ${res.message} (${res.latencyMs} ms)` : `${conn.name}: ${res.message}`,
      );
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
  } else if (id === "dup-conn") {
    emit("duplicate-connection", conn);
  } else if (id.startsWith("move-group:")) {
    const nextGroupId = id.slice("move-group:".length) || null;
    try {
      await api.saveConnection({ ...conn, groupId: nextGroupId });
      emit("refresh");
      showStatus("success", `Moved "${conn.name}"`);
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
  } else if (id === "edit-conn") {
    emit("edit-connection", conn);
  } else if (id === "disconnect-conn") {
    try {
      const res = await api.disconnectConnection(conn.id);
      clearConnectionState(conn.id);
      emit("disconnected", conn.id);
      showStatus("success", `Disconnected ${conn.name} (${res.cancelledQueries} cancelled)`);
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
  } else if (id === "delete-conn") {
    await deleteConnection(conn.id);
  } else {
    return false;
  }
  return true;
}

async function handleDbAction(id: string, conn: ConnectionConfig, db: string): Promise<boolean> {
  if (id === "new-query-db") {
    emit("new-query", { connectionId: conn.id, database: db });
  } else if (id === "paste-table") {
    emit("paste-table", { targetConnectionId: conn.id, targetDatabase: db });
  } else if (id === "import-excel") {
    emit("import-excel", { connectionId: conn.id, database: db });
  } else if (id === "backup-db") {
    emit("open-tools", { kind: "backup", title: `Backup ${db}`, config: { connectionId: conn.id, database: db } });
  } else if (id === "export-multi") {
    emit("open-tools", { kind: "transfer", title: `Export from ${db}`, config: { sourceConnectionId: conn.id, sourceDatabase: db } });
  } else if (id === "create-db") {
    const newDbName = await promptAction({
      title: "Create Database",
      message: `Create a new database on "${conn.name}":`,
      placeholder: "database_name",
      confirmLabel: "Create",
    });
    if (!newDbName) return true;
    const sql = buildCreateDatabaseSql(newDbName, conn.driver);
    const runCreate = async (allowDestructive: boolean) => {
      await api.executeQuery(conn.id, sql, allowDestructive, undefined);
      await loadDatabases(conn);
      showStatus("success", `Created database "${newDbName}"`);
    };
    if (conn.environment === "prod") {
      prodDdlConfirm.conn = conn;
      prodDdlConfirm.database = undefined;
      prodDdlConfirm.sql = sql;
      prodDdlConfirm.risk = "write";
      prodDdlConfirm.action = runCreate;
      prodDdlConfirm.open = true;
    } else {
      try {
        await runCreate(false);
      } catch (err) {
        showStatus("error", err instanceof Error ? err.message : String(err));
      }
    }
  } else if (id === "new-table-tpl") {
    emit("new-query", { connectionId: conn.id, database: db, sql: buildCreateTableTemplate(db, conn.driver) });
  } else if (id === "refresh-db") {
    await refreshDatabaseTables(conn.id, db);
  } else if (id === "copy-db") {
    await navigator.clipboard?.writeText(db).catch(() => undefined);
  } else if (id === "drop-db") {
    const sql = buildDropDatabaseSql(db, conn.driver);
    await executeTreeDdl(conn, undefined, sql, {
      title: "Drop Database",
      message: `Drop database "${db}" on "${conn.name}"? All tables and data inside will be permanently lost.`,
      confirmLabel: "Drop Database",
      risk: "destructive",
      run: async (allowDestructive) => {
        await api.executeQuery(conn.id, sql, allowDestructive, undefined);
        const key = `${conn.id}:${db}`;
        delete expandedDbs[key];
        delete tablesByDb[key];
        emitExpanded();
        await loadDatabases(conn);
        showStatus("success", `Dropped database "${db}"`);
      },
    });
  } else {
    return false;
  }
  return true;
}

async function handleTableAction(id: string, conn: ConnectionConfig, db: string | undefined, tbl: string): Promise<boolean> {
  if (id === "open-table") {
    emit("open-table", { connectionId: conn.id, database: db, tableName: tbl });
  } else if (id.startsWith("detail:")) {
    const subTab = id.slice("detail:".length) as "columns" | "indexes" | "fks" | "triggers" | "ddl";
    emit("open-table-details", { connectionId: conn.id, database: db, tableName: tbl, subTab });
  } else if (id.startsWith("sql:")) {
    const kind = id.slice("sql:".length);
    if (kind === "select") emit("new-query", { connectionId: conn.id, database: db, sql: buildSelectTemplate(db, tbl, conn.driver) });
    else if (kind === "count") emit("new-query", { connectionId: conn.id, database: db, sql: buildCountTemplate(db, tbl, conn.driver) });
    else if (kind === "insert") emit("new-query", { connectionId: conn.id, database: db, sql: buildInsertTemplate(db, tbl, conn.driver, await getColumnsForTable(conn.id, db, tbl)) });
    else if (kind === "update") emit("new-query", { connectionId: conn.id, database: db, sql: buildUpdateTemplate(db, tbl, conn.driver, await getColumnsForTable(conn.id, db, tbl)) });
    else if (kind === "delete") emit("new-query", { connectionId: conn.id, database: db, sql: buildDeleteTemplate(db, tbl, conn.driver, await getColumnsForTable(conn.id, db, tbl)) });
    else if (kind === "ddl") {
      try {
        const res = await api.getDdl(conn.id, tbl, db);
        emit("new-query", { connectionId: conn.id, database: db, sql: `${res.ddl || "-- No DDL returned"}\n` });
      } catch (err) {
        showStatus("error", err instanceof Error ? err.message : String(err));
      }
    }
  } else if (id === "copy-table-data") {
    emit("copy-table", { connectionId: conn.id, database: db, tableName: tbl });
  } else if (id === "copy-table") {
    await navigator.clipboard?.writeText(tbl).catch(() => undefined);
  } else if (id === "copy-fq-table") {
    await navigator.clipboard?.writeText(db ? `${db}.${tbl}` : tbl).catch(() => undefined);
  } else if (id === "copy-ddl") {
    try {
      const res = await api.getDdl(conn.id, tbl, db);
      await navigator.clipboard?.writeText(res.ddl || "").catch(() => undefined);
      showStatus("success", `Copied DDL for "${tbl}"`);
    } catch (err) {
      showStatus("error", err instanceof Error ? err.message : String(err));
    }
  } else if (id === "export-table") {
    const fq = buildQualifiedTable(db, tbl, conn.driver);
    emit("open-tools", { kind: "export", title: `Export ${tbl}`, config: { connectionId: conn.id, database: db, sql: `SELECT * FROM ${fq}` } });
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
    await executeTreeDdl(conn, db, sql, {
      title: "Rename Table",
      message: `Rename table "${tbl}" to "${nextName}"?`,
      confirmLabel: "Rename",
      risk: "write",
      run: async (allowDestructive) => {
        await api.executeQuery(conn.id, sql, allowDestructive, db);
        await refreshDatabaseTables(conn.id, db);
        showStatus("success", `Renamed "${tbl}" to "${nextName}"`);
      },
    });
  } else if (id === "truncate-table") {
    const sql = buildTruncateTableSql(db, tbl, conn.driver);
    await executeTreeDdl(conn, db, sql, {
      title: "Truncate Table",
      message: `Remove all rows from "${tbl}"? This cannot be undone.`,
      confirmLabel: "Truncate",
      risk: "destructive",
      run: async (allowDestructive) => {
        await api.executeQuery(conn.id, sql, allowDestructive, db);
        showStatus("success", `Truncated table "${tbl}"`);
      },
    });
  } else if (id === "drop-table" && db) {
    const sql = buildDropTableSql(db, tbl, conn.driver);
    await executeTreeDdl(conn, db, sql, {
      title: "Drop Table",
      message: `Drop table "${tbl}" and all its data? This cannot be undone.`,
      confirmLabel: "Drop Table",
      risk: "destructive",
      run: async (allowDestructive) => {
        await api.executeQuery(conn.id, sql, allowDestructive, db);
        await refreshDatabaseTables(conn.id, db);
        showStatus("success", `Dropped table "${tbl}"`);
      },
    });
  } else if (id === "delete-redis-key" && db) {
    const sql = `DEL ${tbl}`;
    await executeTreeDdl(conn, db, sql, {
      title: "Delete Redis Key",
      message: `Delete key "${tbl}"? This cannot be undone.`,
      confirmLabel: "Delete",
      risk: "destructive",
      run: async (allowDestructive) => {
        await api.executeQuery(conn.id, sql, allowDestructive, db);
        await refreshDatabaseTables(conn.id, db);
        showStatus("success", `Deleted key "${tbl}"`);
      },
    });
  } else {
    return false;
  }
  return true;
}

async function handleColumnAndSubAction(id: string, conn: ConnectionConfig, db: string | undefined, tbl: string): Promise<boolean> {
  const col = ctxMenu.columnName;
  if (id === "copy-col" && col) {
    await navigator.clipboard?.writeText(col).catch(() => undefined);
  } else if (id === "copy-tbl-col" && col) {
    await navigator.clipboard?.writeText(`${tbl}.${col}`).catch(() => undefined);
  } else if (id === "copy-col-def" && col) {
    const def = `${col} ${ctxMenu.columnDataType ?? ""}${ctxMenu.columnNullable === false ? " NOT NULL" : ""}`.trim();
    await navigator.clipboard?.writeText(def).catch(() => undefined);
  } else if (id === "select-distinct-col" && col) {
    emit("new-query", { connectionId: conn.id, database: db, sql: buildSelectDistinctTemplate(db, tbl, col, conn.driver) });
  } else if (id === "drop-col" && col && db) {
    const sql = buildDropColumnSql(db, tbl, col, conn.driver);
    await executeTreeDdl(conn, db, sql, {
      title: "Drop Column",
      message: `Drop column "${col}" from table "${tbl}"? This cannot be undone.`,
      confirmLabel: "Drop Column",
      risk: "destructive",
      run: async (allowDestructive) => {
        await api.alterTable(conn.id, tbl, { action: "drop_column", columnName: col, database: db, allowDestructive: allowDestructive || undefined });
        await loadTableDetails(conn.id, db, tbl);
        showStatus("success", `Dropped column "${col}"`);
      },
    });
  } else if (id === "copy-sub-name" && ctxMenu.subName) {
    await navigator.clipboard?.writeText(ctxMenu.subName).catch(() => undefined);
  } else if (id === "open-sub-details" && ctxMenu.subKind) {
    const subTab = ctxMenu.subKind === "index" ? "indexes" : ctxMenu.subKind === "fk" ? "fks" : "triggers";
    emit("open-table-details", { connectionId: conn.id, database: db, tableName: tbl, subTab });
  } else if (id === "drop-sub" && db && ctxMenu.subKind && ctxMenu.subName) {
    const subKind = ctxMenu.subKind;
    const subName = ctxMenu.subName;
    const meta =
      subKind === "index"
        ? { title: "Drop Index", noun: "index", action: "drop_index" as const, field: "indexName" }
        : subKind === "fk"
          ? { title: "Drop Foreign Key", noun: "foreign key", action: "drop_fk" as const, field: "fkName" }
          : { title: "Drop Trigger", noun: "trigger", action: "drop_trigger" as const, field: "triggerName" };
    await executeTreeDdl(conn, db, `${meta.title.toUpperCase()} ${subName} ON ${tbl}`, {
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
        await loadTableDetails(conn.id, db, tbl);
        showStatus("success", `Dropped ${meta.noun} "${subName}"`);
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

const filteredConnections = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return props.connections;
  return props.connections.filter(
    (c) => c.name.toLowerCase().includes(q) || c.driver.toLowerCase().includes(q),
  );
});

const ungroupedConnections = computed(() =>
  filteredConnections.value.filter((c) => !c.groupId || !props.groups.some((g) => g.id === c.groupId)),
);

function connectionsInGroup(groupId: string): ConnectionConfig[] {
  return filteredConnections.value.filter((c) => c.groupId === groupId);
}

function visibleDatabasesFor(conn: ConnectionConfig): string[] {
  const all = databasesByConn[conn.id] ?? [];
  if (!conn.visibleDatabases || conn.visibleDatabases.length === 0) {
    return all;
  }
  const allow = new Set(conn.visibleDatabases);
  return all.filter((db) => allow.has(db));
}

function isDbChecked(conn: ConnectionConfig, db: string): boolean {
  if (!conn.visibleDatabases || conn.visibleDatabases.length === 0) return true;
  return conn.visibleDatabases.includes(db);
}

async function toggleDbVisibility(conn: ConnectionConfig, db: string) {
  const all = databasesByConn[conn.id] ?? [];
  const current =
    conn.visibleDatabases && conn.visibleDatabases.length > 0 ? [...conn.visibleDatabases] : [...all];
  const next = current.includes(db) ? current.filter((d) => d !== db) : [...current, db];
  await api.saveConnection({
    ...conn,
    visibleDatabases: next.length === all.length ? null : next,
  });
  emit("refresh");
}

async function createGroup() {
  const name = newGroupName.value.trim();
  if (!name) return;
  await api.saveGroup({
    id: crypto.randomUUID(),
    name,
    orderIndex: props.groups.length,
  });
  newGroupName.value = "";
  showNewGroup.value = false;
  emit("refresh");
}

async function deleteGroup(groupId: string) {
  const grp = props.groups.find((g) => g.id === groupId);
  const ok = await confirmAction({
    title: "Delete Connection Group",
    message: `Delete group "${grp?.name ?? groupId}"? Connections inside will become ungrouped.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  await api.deleteGroup(groupId);
  emit("refresh");
}

async function deleteConnection(connId: string) {
  const conn = props.connections.find((c) => c.id === connId);
  const ok = await confirmAction({
    title: "Delete Connection",
    message: `Delete connection "${conn?.name ?? connId}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  await api.deleteConnection(connId);
  clearConnectionState(connId);
  emit("disconnected", connId);
  emit("refresh");
}

function emitExpanded() {
  emit("expanded-change", {
    conns: Object.keys(expandedConns).filter((k) => expandedConns[k]),
    dbs: Object.keys(expandedDbs).filter((k) => expandedDbs[k]),
  });
}

async function hydrateExpanded(conns: string[], dbs: string[]) {
  for (const cid of conns) {
    expandedConns[cid] = true;
    const conn = props.connections.find((c) => c.id === cid);
    if (conn && !databasesByConn[cid]) {
      await loadDatabases(conn);
    }
  }
  for (const key of dbs) {
    expandedDbs[key] = true;
    const idx = key.indexOf(":");
    if (idx > 0) {
      const cid = key.slice(0, idx);
      const db = key.slice(idx + 1);
      if (!tablesByDb[key]) {
        await loadTables(cid, db);
      }
    }
  }
}

async function toggleConnection(conn: ConnectionConfig) {
  emit("select-connection", conn.id);
  const next = !expandedConns[conn.id];
  expandedConns[conn.id] = next;
  emitExpanded();
  if (next && !databasesByConn[conn.id]) {
    await loadDatabases(conn);
  }
}

async function loadDatabases(conn: ConnectionConfig) {
  loadingConn[conn.id] = true;
  connError[conn.id] = "";
  try {
    const dbs = await api.listDatabases(conn.id);
    markConnected(conn.id);
    databasesByConn[conn.id] = dbs;
    seedDatabases(conn.id, dbs);
    if (conn.database && dbs.includes(conn.database)) {
      const dbKey = `${conn.id}:${conn.database}`;
      expandedDbs[dbKey] = true;
      await loadTables(conn.id, conn.database);
    }
  } catch (err) {
    markDisconnected(conn.id);
    connError[conn.id] = err instanceof Error ? err.message : String(err);
  } finally {
    loadingConn[conn.id] = false;
  }
}

watch(
  connectedConns,
  (map) => {
    for (const cid of Object.keys(expandedConns)) {
      if (expandedConns[cid] && map[cid] === false) {
        clearConnectionState(cid);
      }
    }
  },
  { deep: true },
);

async function toggleDatabase(connId: string, db: string) {
  const key = `${connId}:${db}`;
  const next = !expandedDbs[key];
  expandedDbs[key] = next;
  emitExpanded();
  if (next && !tablesByDb[key]) {
    await loadTables(connId, db);
  }
}

async function loadTables(connId: string, db: string) {
  const key = `${connId}:${db}`;
  loadingDb[key] = true;
  try {
    const tbls = await api.listTables(connId, db);
    tablesByDb[key] = tbls;
    seedTables(connId, db, tbls);
  } catch (err) {
    connError[connId] = err instanceof Error ? err.message : String(err);
  } finally {
    loadingDb[key] = false;
  }
}

async function loadTableDetails(connId: string, db: string, tableName: string) {
  const key = `${connId}:${db}:${tableName}`;
  loadingTableDetails[key] = true;
  tableDetailsError[key] = "";
  try {
    const det = await api.getTableDetails(connId, tableName, db);
    tableDetailsByKey[key] = det;
    columnsByTable[key] = det.columns;
    seedColumns(connId, db, tableName, det.columns);
  } catch (err) {
    try {
      const cols = await api.listColumns(connId, tableName, db);
      tableDetailsByKey[key] = {
        tableName,
        database: db,
        ddl: "",
        columns: cols,
        indexes: [],
        foreignKeys: [],
        triggers: [],
      };
      columnsByTable[key] = cols;
      seedColumns(connId, db, tableName, cols);
    } catch {
      tableDetailsError[key] = err instanceof Error ? err.message : String(err);
    }
  } finally {
    loadingTableDetails[key] = false;
  }
}

async function toggleTable(connId: string, db: string, tableName: string) {
  const key = `${connId}:${db}:${tableName}`;
  const next = !expandedTables[key];
  expandedTables[key] = next;
  if (next && !tableDetailsByKey[key]) {
    await loadTableDetails(connId, db, tableName);
  }
}

function toggleNewGroup() {
  showNewGroup.value = !showNewGroup.value;
}

defineExpose({ toggleNewGroup, hydrateExpanded });
</script>

<template>
  <aside
    tabindex="0"
    class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
    @keydown="handleExplorerKeydown"
  >
    <!-- Search & Inline Group Form (Header title/actions live in DockPanelHost) -->
    <div class="p-2 border-b dbn-border space-y-2 flex-shrink-0">
      <div v-if="showNewGroup" class="flex items-center gap-1">
        <input
          v-model="newGroupName"
          class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
          placeholder="Group name..."
          @keydown.enter.prevent="createGroup"
        />
        <button type="button" class="px-2 py-1 rounded dbn-elevated border dbn-border" @click="createGroup">
          Add
        </button>
      </div>

      <div class="relative">
        <AppIcon name="search" size-class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
        <input
          v-model="search"
          class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
          placeholder="Filter connections..."
        />
      </div>

      <div
        v-if="statusBanner"
        class="flex items-center justify-between gap-1.5 px-2 py-1 rounded border text-[11px]"
        :class="statusBanner.kind === 'success' ? 'dbn-alert-success' : 'dbn-alert-error'"
      >
        <span class="truncate">{{ statusBanner.text }}</span>
        <button type="button" aria-label="Dismiss status" class="w-4 h-4 flex items-center justify-center rounded opacity-75 hover:opacity-100 flex-shrink-0" @click="statusBanner = null">
          <X class="w-3 h-3" />
        </button>
      </div>
    </div>

    <!-- Tree -->
    <div ref="treeContainerRef" class="flex-1 overflow-y-auto p-1.5 space-y-1" @contextmenu.prevent="openPanelMenu($event)">
      <!-- Named Groups -->
      <div v-for="group in groups" :key="group.id" class="space-y-0.5">
        <div
          data-nav-item
          tabindex="-1"
          class="group flex items-center justify-between h-7 px-1.5 rounded hover:opacity-85 cursor-pointer"
          @click="expandedGroups[group.id] = !(expandedGroups[group.id] ?? true)"
          @contextmenu.prevent.stop="openGroupMenu($event, group)"
        >
          <span class="flex items-center gap-1.5 font-medium truncate">
            <ChevronDown v-if="expandedGroups[group.id] ?? true" class="w-3.5 h-3.5 dbn-muted" />
            <ChevronRight v-else class="w-3.5 h-3.5 dbn-muted" />
            <AppIcon name="folder" size-class="w-3.5 h-3.5 dbn-text-warning" />
            <span class="truncate">{{ group.name }}</span>
          </span>
          <button
            type="button"
            class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
            title="Delete group"
            @click.stop="deleteGroup(group.id)"
          >
            <AppIcon name="trash" size-class="w-3 h-3" />
          </button>
        </div>

        <div v-if="expandedGroups[group.id] ?? true" class="pl-3 space-y-0.5">
          <ExplorerConnectionNode
            v-for="conn in connectionsInGroup(group.id)"
            :key="conn.id"
            :conn="conn"
            :connected="!!connectedConns[conn.id]"
            :active="activeConnectionId === conn.id"
            :expanded="!!expandedConns[conn.id]"
            :loading="!!loadingConn[conn.id]"
            :error="connError[conn.id]"
            :db-filter-open="dbFilterConnId === conn.id"
            :all-databases="databasesByConn[conn.id] ?? []"
            :visible-databases="visibleDatabasesFor(conn)"
            :expanded-dbs="expandedDbs"
            :loading-db="loadingDb"
            :tables-by-db="tablesByDb"
            :expanded-tables="expandedTables"
            :loading-table-details="loadingTableDetails"
            :table-details-error="tableDetailsError"
            :table-details-by-key="tableDetailsByKey"
            :is-table-active="isTableActive"
            :is-db-checked="isDbChecked"
            @toggle-conn="toggleConnection(conn)"
            @context-menu-conn="openConnMenu($event, conn)"
            @toggle-db-filter="toggleDbFilter(conn)"
            @refresh-conn="loadDatabases(conn)"
            @edit-conn="emit('edit-connection', conn)"
            @delete-conn="deleteConnection(conn.id)"
            @toggle-db-visibility="toggleDbVisibility(conn, $event)"
            @toggle-db="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: $event }; toggleDatabase(conn.id, $event)"
            @context-menu-db="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: $event.db }; openDbMenu($event.ev, conn, $event.db)"
            @import-excel="emit('import-excel', { connectionId: conn.id, database: $event })"
            @open-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: $event.db, tableName: $event.tableName }; emit('open-table', { connectionId: conn.id, database: $event.db, tableName: $event.tableName })"
            @toggle-table="toggleTable(conn.id, $event.db, $event.tableName)"
            @open-table-details="emit('open-table-details', { connectionId: conn.id, database: $event.db, tableName: $event.tableName, subTab: $event.subTab })"
            @context-menu-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: $event.db, tableName: $event.tableName }; openTableMenu($event.ev, conn, $event.db, $event.tableName)"
            @context-menu-column="openColumnMenu($event.ev, conn, $event.db, $event.tableName, $event)"
            @context-menu-index="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'index', $event.indexName)"
            @context-menu-fk="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'fk', $event.fkName)"
            @context-menu-trigger="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'trigger', $event.triggerName)"
          />
        </div>
      </div>

      <!-- Ungrouped Connections -->
      <ExplorerConnectionNode
        v-for="conn in ungroupedConnections"
        :key="conn.id"
        :conn="conn"
        :connected="!!connectedConns[conn.id]"
        :active="activeConnectionId === conn.id"
        :expanded="!!expandedConns[conn.id]"
        :loading="!!loadingConn[conn.id]"
        :error="connError[conn.id]"
        :db-filter-open="dbFilterConnId === conn.id"
        :all-databases="databasesByConn[conn.id] ?? []"
        :visible-databases="visibleDatabasesFor(conn)"
        :expanded-dbs="expandedDbs"
        :loading-db="loadingDb"
        :tables-by-db="tablesByDb"
        :expanded-tables="expandedTables"
        :loading-table-details="loadingTableDetails"
        :table-details-error="tableDetailsError"
        :table-details-by-key="tableDetailsByKey"
        :is-table-active="isTableActive"
        :is-db-checked="isDbChecked"
        @toggle-conn="toggleConnection(conn)"
        @context-menu-conn="openConnMenu($event, conn)"
        @toggle-db-filter="toggleDbFilter(conn)"
        @refresh-conn="loadDatabases(conn)"
        @edit-conn="emit('edit-connection', conn)"
        @delete-conn="deleteConnection(conn.id)"
        @toggle-db-visibility="toggleDbVisibility(conn, $event)"
        @toggle-db="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: $event }; toggleDatabase(conn.id, $event)"
        @context-menu-db="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: $event.db }; openDbMenu($event.ev, conn, $event.db)"
        @import-excel="emit('import-excel', { connectionId: conn.id, database: $event })"
        @open-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: $event.db, tableName: $event.tableName }; emit('open-table', { connectionId: conn.id, database: $event.db, tableName: $event.tableName })"
        @toggle-table="toggleTable(conn.id, $event.db, $event.tableName)"
        @open-table-details="emit('open-table-details', { connectionId: conn.id, database: $event.db, tableName: $event.tableName, subTab: $event.subTab })"
        @context-menu-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: $event.db, tableName: $event.tableName }; openTableMenu($event.ev, conn, $event.db, $event.tableName)"
        @context-menu-column="openColumnMenu($event.ev, conn, $event.db, $event.tableName, $event)"
        @context-menu-index="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'index', $event.indexName)"
        @context-menu-fk="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'fk', $event.fkName)"
        @context-menu-trigger="openSubObjectMenu($event.ev, conn, $event.db, $event.tableName, 'trigger', $event.triggerName)"
      />

      <div v-if="connections.length === 0" class="dbn-muted p-3 text-center">
        Click <strong>+</strong> to add SQLite, MariaDB, ClickHouse, or Redis.
      </div>
    </div>

    <AppContextMenu
      :open="ctxMenu.open"
      :x="ctxMenu.x"
      :y="ctxMenu.y"
      :items="ctxMenu.items"
      @close="ctxMenu.open = false"
      @select="onSelectContext"
    />

    <ProdConfirmDialog
      :open="prodDdlConfirm.open"
      :connection-name="prodDdlConfirm.conn?.name || 'Production'"
      :database="prodDdlConfirm.database"
      :sql="prodDdlConfirm.sql"
      :risk="prodDdlConfirm.risk"
      @cancel="prodDdlConfirm.open = false; prodDdlConfirm.action = null"
      @confirm="onProdDdlConfirmed"
    />
  </aside>
</template>
