<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ChevronDown, ChevronRight, X } from "lucide-vue-next";
import { api, type ConnectionConfig, type ConnectionGroup, type TableColumnInfo, type TableDetails, type TaskKind } from "@/lib/api";
import AppContextMenu from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import ProdConfirmDialog from "@/features/connections/ProdConfirmDialog.vue";
import ExplorerConnectionNode from "@/features/explorer/ExplorerConnectionNode.vue";
import { useExplorerContextMenu } from "@/features/explorer/useExplorerContextMenu";
import { useSchemaCache } from "@/features/editor/useSchemaCache";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction } from "@/composables/useConfirm";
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
  (e: "open-sessions"): void;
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
  return (
    !!props.activeTable &&
    props.activeTable.connectionId === connectionId &&
    (props.activeTable.database ?? "") === (database ?? "") &&
    props.activeTable.tableName === tableName
  );
}

watch(
  () =>
    props.activeTable
      ? `${props.activeTable.connectionId}:${props.activeTable.database ?? ""}:${props.activeTable.tableName}`
      : "",
  () => {
    const t = props.activeTable;
    if (t) {
      selectedExplorerNode.value = {
        kind: "table",
        connectionId: t.connectionId,
        database: t.database ?? "",
        tableName: t.tableName,
      };
    } else if (selectedExplorerNode.value?.kind === "table") {
      selectedExplorerNode.value = null;
    }
    const container = treeContainerRef.value;
    const activeEl = container?.querySelector<HTMLElement>('[data-nav-active="true"]');
    if (container && activeEl) {
      const cRect = container.getBoundingClientRect();
      const eRect = activeEl.getBoundingClientRect();
      const pad = 8;
      if (eRect.top < cRect.top + pad) {
        container.scrollTop -= cRect.top + pad - eRect.top;
      } else if (eRect.bottom > cRect.bottom - pad) {
        container.scrollTop += eRect.bottom - (cRect.bottom - pad);
      }
    }
  },
  { flush: "post" },
);

function connectionNodeProps(conn: ConnectionConfig) {
  return {
    conn,
    connected: !!connectedConns[conn.id],
    active: props.activeConnectionId === conn.id,
    expanded: !!expandedConns[conn.id],
    loading: !!loadingConn[conn.id],
    error: connError[conn.id],
    dbFilterOpen: dbFilterConnId.value === conn.id,
    allDatabases: databasesByConn[conn.id] ?? [],
    visibleDatabases: visibleDatabasesFor(conn),
    expandedDbs,
    loadingDb,
    tablesByDb,
    expandedTables,
    loadingTableDetails,
    tableDetailsError,
    tableDetailsByKey,
    isTableActive,
    isDbChecked,
  };
}

function connectionNodeListeners(conn: ConnectionConfig) {
  return {
    "toggle-conn": () => toggleConnection(conn),
    "context-menu-conn": (ev: MouseEvent) => openConnMenu(ev, conn),
    "toggle-db-filter": () => toggleDbFilter(conn),
    "refresh-conn": () => loadDatabases(conn),
    "edit-conn": () => emit("edit-connection", conn),
    "delete-conn": () => deleteConnection(conn.id),
    "toggle-db-visibility": (db: string) => toggleDbVisibility(conn, db),
    "toggle-db": (db: string) => {
      selectedExplorerNode.value = { kind: "db", connectionId: conn.id, database: db };
      void toggleDatabase(conn.id, db);
    },
    "context-menu-db": (payload: { ev: MouseEvent; db: string }) => {
      selectedExplorerNode.value = { kind: "db", connectionId: conn.id, database: payload.db };
      openDbMenu(payload.ev, conn, payload.db);
    },
    "import-excel": (db: string) => emit("import-excel", { connectionId: conn.id, database: db }),
    "open-table": (payload: { db: string; tableName: string }) => {
      selectedExplorerNode.value = { kind: "table", connectionId: conn.id, database: payload.db, tableName: payload.tableName };
      emit("open-table", { connectionId: conn.id, database: payload.db, tableName: payload.tableName });
    },
    "toggle-table": (payload: { db: string; tableName: string }) => toggleTable(conn.id, payload.db, payload.tableName),
    "open-table-details": (payload: { db: string; tableName: string; subTab: "columns" | "indexes" | "fks" | "triggers" | "ddl" }) =>
      emit("open-table-details", { connectionId: conn.id, database: payload.db, tableName: payload.tableName, subTab: payload.subTab }),
    "context-menu-table": (payload: { ev: MouseEvent; db: string; tableName: string }) => {
      selectedExplorerNode.value = { kind: "table", connectionId: conn.id, database: payload.db, tableName: payload.tableName };
      openTableMenu(payload.ev, conn, payload.db, payload.tableName);
    },
    "context-menu-column": (payload: { ev: MouseEvent; db: string; tableName: string; column: string; dataType?: string; nullable?: boolean }) =>
      openColumnMenu(payload.ev, conn, payload.db, payload.tableName, payload),
    "context-menu-index": (payload: { ev: MouseEvent; db: string; tableName: string; indexName: string }) =>
      openSubObjectMenu(payload.ev, conn, payload.db, payload.tableName, "index", payload.indexName),
    "context-menu-fk": (payload: { ev: MouseEvent; db: string; tableName: string; fkName: string }) =>
      openSubObjectMenu(payload.ev, conn, payload.db, payload.tableName, "fk", payload.fkName),
    "context-menu-trigger": (payload: { ev: MouseEvent; db: string; tableName: string; triggerName: string }) =>
      openSubObjectMenu(payload.ev, conn, payload.db, payload.tableName, "trigger", payload.triggerName),
  };
}

function handleExplorerKeydown(ev: KeyboardEvent) {
  handleListKeydown(ev, treeContainerRef.value);
  const target = ev.target as HTMLElement | null;
  if (
    target &&
    (target.tagName === "INPUT" ||
      target.tagName === "TEXTAREA" ||
      target.tagName === "SELECT" ||
      target.isContentEditable)
  ) {
    return;
  }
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

const {
  ctxMenu,
  openGroupMenu,
  openPanelMenu,
  openConnMenu,
  openDbMenu,
  openTableMenu,
  openColumnMenu,
  openSubObjectMenu,
  onSelectContext,
} = useExplorerContextMenu({
  getGroups: () => props.groups,
  getCopiedTable: () => props.copiedTable,
  expandedGroups,
  expandedConns,
  expandedDbs,
  expandedTables,
  tablesByDb,
  showNewGroup,
  visibleDatabasesFor,
  loadDatabases,
  loadTables,
  loadTableDetails,
  refreshDatabaseTables,
  getColumnsForTable,
  toggleDbFilter,
  deleteGroup,
  deleteConnection,
  clearConnectionState,
  emitExpanded,
  ensureSchema,
  executeTreeDdl,
  openProdDdlPrompt: (conn, database, sql, risk, run) => {
    prodDdlConfirm.conn = conn;
    prodDdlConfirm.database = database;
    prodDdlConfirm.sql = sql;
    prodDdlConfirm.risk = risk;
    prodDdlConfirm.action = run;
    prodDdlConfirm.open = true;
  },
  showStatus,
  onNewConnection: () => emit("new-connection"),
  onEditConnection: (conn) => emit("edit-connection", conn),
  onDuplicateConnection: (conn) => emit("duplicate-connection", conn),
  onImportExcel: (payload) => emit("import-excel", payload),
  onOpenDrivers: () => emit("open-drivers"),
  onRefresh: () => emit("refresh"),
  onNewQuery: (payload) => emit("new-query", payload),
  onOpenTools: (payload) => emit("open-tools", payload),
  onSelectConnection: (id) => emit("select-connection", id),
  onOpenSessions: () => emit("open-sessions"),
  onDisconnected: (connectionId) => emit("disconnected", connectionId),
  onPasteTable: (payload) => emit("paste-table", payload),
  onOpenTable: (payload) => emit("open-table", payload),
  onOpenTableDetails: (payload) => emit("open-table-details", payload),
  onCopyTable: (payload) => emit("copy-table", payload),
});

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

const visibleGroups = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return props.groups;
  return props.groups.filter(
    (g) => g.name.toLowerCase().includes(q) || connectionsInGroup(g.id).length > 0,
  );
});

function connectionsInGroup(groupId: string): ConnectionConfig[] {
  return filteredConnections.value.filter((c) => c.groupId === groupId);
}

function visibleDatabasesFor(conn: ConnectionConfig): string[] {
  const all = databasesByConn[conn.id] ?? [];
  if (conn.visibleDatabases == null) {
    return all;
  }
  const allow = new Set(conn.visibleDatabases);
  return all.filter((db) => allow.has(db));
}

function isDbChecked(conn: ConnectionConfig, db: string): boolean {
  if (conn.visibleDatabases == null) return true;
  return conn.visibleDatabases.includes(db);
}

async function toggleDbVisibility(conn: ConnectionConfig, db: string) {
  const all = databasesByConn[conn.id] ?? [];
  const current = conn.visibleDatabases != null ? [...conn.visibleDatabases] : [...all];
  const next = current.includes(db) ? current.filter((d) => d !== db) : [...current, db];
  try {
    await api.saveConnection({
      ...conn,
      visibleDatabases: next.length === all.length ? null : next,
    });
    emit("refresh");
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
}

async function createGroup() {
  const name = newGroupName.value.trim();
  if (!name) return;
  try {
    await api.saveGroup({
      id: crypto.randomUUID(),
      name,
      orderIndex: props.groups.length,
    });
    newGroupName.value = "";
    showNewGroup.value = false;
    emit("refresh");
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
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
  try {
    await api.deleteGroup(groupId);
    emit("refresh");
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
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
  try {
    await api.deleteConnection(connId);
    clearConnectionState(connId);
    emit("disconnected", connId);
    emit("refresh");
  } catch (err) {
    showStatus("error", err instanceof Error ? err.message : String(err));
  }
}

function emitExpanded() {
  emit("expanded-change", {
    conns: Object.keys(expandedConns).filter((k) => expandedConns[k]),
    dbs: Object.keys(expandedDbs).filter((k) => expandedDbs[k]),
  });
}

async function hydrateExpanded(conns: string[], dbs: string[]) {
  for (const cid of conns) {
    const conn = props.connections.find((c) => c.id === cid);
    if (!conn) continue;
    expandedConns[cid] = true;
    if (!databasesByConn[cid]) {
      await loadDatabases(conn);
    }
  }
  for (const key of dbs) {
    const idx = key.indexOf(":");
    if (idx <= 0) continue;
    const cid = key.slice(0, idx);
    const db = key.slice(idx + 1);
    if (!connectedConns[cid] || !(databasesByConn[cid] ?? []).includes(db)) continue;
    expandedDbs[key] = true;
    if (!tablesByDb[key]) {
      await loadTables(cid, db);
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
      if (expandedConns[cid] && map[cid] === false && !connError[cid]) {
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
      <div v-for="group in visibleGroups" :key="group.id" class="space-y-0.5">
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
            v-bind="connectionNodeProps(conn)"
            v-on="connectionNodeListeners(conn)"
          />
        </div>
      </div>

      <!-- Ungrouped Connections -->
      <ExplorerConnectionNode
        v-for="conn in ungroupedConnections"
        :key="conn.id"
        v-bind="connectionNodeProps(conn)"
        v-on="connectionNodeListeners(conn)"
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
