<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";
import { ChevronDown, ChevronRight, FileSpreadsheet } from "lucide-vue-next";
import { api, type ConnectionConfig, type ConnectionGroup, type TableColumnInfo, type TableDetails } from "@/lib/api";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import ExplorerTableNode from "@/features/explorer/ExplorerTableNode.vue";
import { useSchemaCache } from "@/features/editor/useSchemaCache";
import { handleListKeydown } from "@/composables/useListKeyNav";

const props = defineProps<{
  groups: ConnectionGroup[];
  connections: ConnectionConfig[];
  activeConnectionId: string;
  activeTable?: { connectionId: string; database?: string; tableName: string } | null;
  copiedTable?: { connectionId: string; database?: string; tableName: string } | null;
}>();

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

const emit = defineEmits<{
  (e: "select-connection", id: string): void;
  (e: "new-connection"): void;
  (e: "edit-connection", conn: ConnectionConfig): void;
  (e: "open-drivers"): void;
  (e: "import-excel", payload: { connectionId: string; database: string }): void;
  (e: "new-query", payload: { connectionId: string; database?: string; sql?: string }): void;
  (e: "open-table", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "open-table-details", payload: { connectionId: string; database?: string; tableName: string; subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl" }): void;
  (e: "copy-table", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "paste-table", payload: { targetConnectionId: string; targetDatabase?: string }): void;
  (e: "expanded-change", payload: { conns: string[]; dbs: string[] }): void;
  (e: "refresh"): void;
}>();

const selectedExplorerNode = ref<
  | { kind: "db"; connectionId: string; database: string }
  | { kind: "table"; connectionId: string; database: string; tableName: string }
  | null
>(null);

const treeContainerRef = ref<HTMLElement | null>(null);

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
const ctxMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  conn?: ConnectionConfig;
  database?: string;
  tableName?: string;
  columnName?: string;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, items: [] });

function openConnMenu(ev: MouseEvent, conn: ConnectionConfig) {
  ctxMenu.conn = conn;
  ctxMenu.database = conn.database || undefined;
  ctxMenu.tableName = undefined;
  ctxMenu.columnName = undefined;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "new-query", label: "New Query", icon: "query" },
    { id: "refresh-conn", label: "Refresh Databases", icon: "refresh" },
    { id: "edit-conn", label: "Edit Connection", icon: "edit" },
    { id: "div", label: "", divider: true },
    { id: "delete-conn", label: "Delete Connection", icon: "trash", danger: true },
  ];
  ctxMenu.open = true;
}

function openDbMenu(ev: MouseEvent, conn: ConnectionConfig, db: string) {
  ctxMenu.conn = conn;
  ctxMenu.database = db;
  ctxMenu.tableName = undefined;
  ctxMenu.columnName = undefined;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [
    { id: "new-query-db", label: "New Query in Database", icon: "query" },
    { id: "refresh-db", label: "Refresh Tables", icon: "refresh" },
    { id: "copy-db", label: "Copy Database Name", icon: "edit" },
  ];
  if (props.copiedTable && conn.driver !== "redis") {
    items.unshift({
      id: "paste-table",
      label: `Paste Table (${props.copiedTable.tableName})...`,
      icon: "table",
      shortcut: "Ctrl+V",
    });
  }
  if (conn.driver !== "redis") {
    items.splice(props.copiedTable ? 2 : 1, 0, { id: "import-excel", label: "Import Excel Here...", icon: "sql-files" });
  }
  ctxMenu.items = items;
  ctxMenu.open = true;
}

function openTableMenu(ev: MouseEvent, conn: ConnectionConfig, db: string, tbl: string) {
  ctxMenu.conn = conn;
  ctxMenu.database = db;
  ctxMenu.tableName = tbl;
  ctxMenu.columnName = undefined;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "open-table", label: "Open Table Data", icon: "table" },
    { id: "view-detail", label: "View Detail (DDL / Columns / Indexes)", icon: "columns" },
    { id: "select-top", label: "New SELECT Query", icon: "query" },
    { id: "div", label: "", divider: true },
    { id: "copy-table-data", label: "Copy Table Data", icon: "table", shortcut: "Ctrl+C" },
    { id: "copy-table", label: "Copy Table Name", icon: "edit" },
    { id: "copy-fq-table", label: "Copy Qualified Name (db.table)", icon: "edit" },
  ];
  ctxMenu.open = true;
}

function openColumnMenu(ev: MouseEvent, conn: ConnectionConfig, db: string, tbl: string, col: string) {
  ctxMenu.conn = conn;
  ctxMenu.database = db;
  ctxMenu.tableName = tbl;
  ctxMenu.columnName = col;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "copy-col", label: "Copy Column Name", icon: "columns" },
    { id: "copy-tbl-col", label: "Copy table.column", icon: "edit" },
  ];
  ctxMenu.open = true;
}

async function onSelectContext(id: string) {
  const conn = ctxMenu.conn;
  const db = ctxMenu.database;
  const tbl = ctxMenu.tableName;
  const col = ctxMenu.columnName;
  if (!conn) return;
  if (id === "new-query") emit("new-query", { connectionId: conn.id, database: db });
  else if (id === "refresh-conn") await loadDatabases(conn);
  else if (id === "edit-conn") emit("edit-connection", conn);
  else if (id === "delete-conn") await deleteConnection(conn.id);
  else if (id === "new-query-db" && db) emit("new-query", { connectionId: conn.id, database: db });
  else if (id === "paste-table" && db) emit("paste-table", { targetConnectionId: conn.id, targetDatabase: db });
  else if (id === "import-excel" && db) emit("import-excel", { connectionId: conn.id, database: db });
  else if (id === "refresh-db" && db) {
    expandedDbs[`${conn.id}:${db}`] = false;
    await toggleDatabase(conn.id, db);
  } else if (id === "copy-db" && db) await navigator.clipboard?.writeText(db).catch(() => undefined);
  else if (id === "open-table" && tbl) emit("open-table", { connectionId: conn.id, database: db, tableName: tbl });
  else if (id === "view-detail" && tbl) emit("open-table-details", { connectionId: conn.id, database: db, tableName: tbl, subTab: "columns" });
  else if (id === "copy-table-data" && tbl) emit("copy-table", { connectionId: conn.id, database: db, tableName: tbl });
  else if (id === "select-top" && tbl) {
    const target = db && conn.driver !== "sqlite" ? `${db}.${tbl}` : tbl;
    emit("new-query", { connectionId: conn.id, database: db, sql: `SELECT *\nFROM ${target}\nLIMIT 100;\n` });
  } else if (id === "copy-table" && tbl) await navigator.clipboard?.writeText(tbl).catch(() => undefined);
  else if (id === "copy-fq-table" && tbl) {
    await navigator.clipboard?.writeText(db ? `${db}.${tbl}` : tbl).catch(() => undefined);
  } else if (id === "copy-col" && col) await navigator.clipboard?.writeText(col).catch(() => undefined);
  else if (id === "copy-tbl-col" && col && tbl) {
    await navigator.clipboard?.writeText(`${tbl}.${col}`).catch(() => undefined);
  }
}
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
const { seedDatabases, seedTables, seedColumns } = useSchemaCache();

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
  await api.deleteGroup(groupId);
  emit("refresh");
}

async function deleteConnection(connId: string) {
  await api.deleteConnection(connId);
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
    databasesByConn[conn.id] = dbs;
    seedDatabases(conn.id, dbs);
    if (conn.database && dbs.includes(conn.database)) {
      const dbKey = `${conn.id}:${conn.database}`;
      expandedDbs[dbKey] = true;
      await loadTables(conn.id, conn.database);
    }
  } catch (err) {
    connError[conn.id] = err instanceof Error ? err.message : String(err);
  } finally {
    loadingConn[conn.id] = false;
  }
}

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

async function toggleTable(connId: string, db: string, tableName: string) {
  const key = `${connId}:${db}:${tableName}`;
  const next = !expandedTables[key];
  expandedTables[key] = next;
  if (next && !tableDetailsByKey[key]) {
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
}

function envBadgeClass(env: ConnectionConfig["environment"]): string {
  if (env === "prod") return "bg-rose-500/15 dbn-text-danger border-rose-500/40";
  if (env === "staging") return "bg-amber-500/15 dbn-text-warning border-amber-500/40";
  return "dbn-elevated dbn-muted dbn-border";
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
    </div>

    <!-- Tree -->
    <div ref="treeContainerRef" class="flex-1 overflow-y-auto p-1.5 space-y-1">
      <!-- Named Groups -->
      <div v-for="group in groups" :key="group.id" class="space-y-0.5">
        <div
          data-nav-item
          tabindex="-1"
          class="group flex items-center justify-between h-7 px-1.5 rounded hover:opacity-85 cursor-pointer"
          @click="expandedGroups[group.id] = !(expandedGroups[group.id] ?? true)"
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
          <div v-for="conn in connectionsInGroup(group.id)" :key="conn.id">
            <div
              data-nav-item
              tabindex="-1"
              class="group flex items-center justify-between h-7 px-1.5 rounded border border-transparent cursor-pointer"
              :class="activeConnectionId === conn.id ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
              @click="toggleConnection(conn)"
              @contextmenu.prevent="openConnMenu($event, conn)"
            >
              <span class="flex items-center gap-1.5 min-w-0">
                <ChevronDown v-if="expandedConns[conn.id]" class="w-3 h-3 flex-shrink-0 dbn-muted" />
                <ChevronRight v-else class="w-3 h-3 flex-shrink-0 dbn-muted" />
                <AppIcon name="server" size-class="w-3.5 h-3.5 flex-shrink-0 dbn-text-info" />
                <span class="truncate">{{ conn.name }}</span>
                <span class="px-1 rounded border text-[11px]" :class="envBadgeClass(conn.environment)">
                  {{ conn.environment }}
                </span>
              </span>
              <span class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 flex items-center gap-0.5">
                <button
                  type="button"
                  aria-label="Filter visible databases"
                  class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100"
                  title="Filter visible databases"
                  @click.stop="dbFilterConnId = dbFilterConnId === conn.id ? null : conn.id"
                >
                  <AppIcon name="filter" size-class="w-3 h-3" />
                </button>
                <button type="button" aria-label="Refresh databases" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100" title="Refresh" @click.stop="loadDatabases(conn)">
                  <AppIcon name="refresh" size-class="w-3 h-3" />
                </button>
                <button type="button" aria-label="Edit connection" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100" title="Edit" @click.stop="emit('edit-connection', conn)">
                  <AppIcon name="edit" size-class="w-3 h-3" />
                </button>
                <button type="button" aria-label="Delete connection" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:text-[var(--dbn-danger)]" title="Delete" @click.stop="deleteConnection(conn.id)">
                  <AppIcon name="trash" size-class="w-3 h-3" />
                </button>
              </span>
            </div>

            <!-- Database Visibility Checklist -->
            <div
              v-if="dbFilterConnId === conn.id && (databasesByConn[conn.id]?.length ?? 0) > 0"
              class="ml-4 my-1 p-2 rounded border dbn-border dbn-elevated space-y-1 max-h-40 overflow-y-auto"
            >
              <div class="text-[11px] font-medium dbn-muted">Visible Databases</div>
              <div
                v-for="db in databasesByConn[conn.id]"
                :key="db"
                class="flex items-center gap-1.5 text-[11px]"
              >
                <AppCheckbox
                  :model-value="isDbChecked(conn, db)"
                  @change="toggleDbVisibility(conn, db)"
                >
                  <span class="truncate">{{ db }}</span>
                </AppCheckbox>
              </div>
            </div>

            <!-- Databases under connection -->
            <div v-if="expandedConns[conn.id]" class="pl-3.5 space-y-px mt-0.5">
              <div v-if="loadingConn[conn.id]" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
              <div v-else-if="connError[conn.id]" class="text-[11px] dbn-text-danger px-2 py-0.5 break-words">
                {{ connError[conn.id] }}
              </div>
              <div v-for="db in visibleDatabasesFor(conn)" :key="db">
                <div
                  data-nav-item
                  tabindex="-1"
                  class="group flex items-center justify-between h-6 px-1.5 rounded hover:opacity-85 cursor-pointer"
                  @click="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: db }; toggleDatabase(conn.id, db)"
                  @contextmenu.prevent="selectedExplorerNode = { kind: 'db', connectionId: conn.id, database: db }; openDbMenu($event, conn, db)"
                >
                  <span class="flex items-center gap-1.5 truncate">
                    <ChevronDown v-if="expandedDbs[`${conn.id}:${db}`]" class="w-3 h-3 dbn-muted" />
                    <ChevronRight v-else class="w-3 h-3 dbn-muted" />
                    <AppIcon name="database" size-class="w-3 h-3 dbn-text-violet flex-shrink-0" />
                    <span class="truncate">{{ db }}</span>
                  </span>
                  <button
                    v-if="conn.driver !== 'redis'"
                    type="button"
                    title="Import Excel into this database"
                    class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-success)] w-6 h-6 flex items-center justify-center rounded"
                    @click.stop="emit('import-excel', { connectionId: conn.id, database: db })"
                  >
                    <FileSpreadsheet class="w-3 h-3" />
                  </button>
                </div>

                <!-- Tables under database -->
                <div v-if="expandedDbs[`${conn.id}:${db}`]" class="pl-3.5 space-y-px">
                  <div v-if="loadingDb[`${conn.id}:${db}`]" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
                  <ExplorerTableNode
                    v-for="tbl in tablesByDb[`${conn.id}:${db}`] ?? []"
                    :key="tbl"
                    :connection-id="conn.id"
                    :database="db"
                    :table-name="tbl"
                    :active="isTableActive(conn.id, db, tbl)"
                    :expanded="!!expandedTables[`${conn.id}:${db}:${tbl}`]"
                    :loading="!!loadingTableDetails[`${conn.id}:${db}:${tbl}`]"
                    :error="tableDetailsError[`${conn.id}:${db}:${tbl}`]"
                    :details="tableDetailsByKey[`${conn.id}:${db}:${tbl}`]"
                    @open-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: db, tableName: tbl }; emit('open-table', { connectionId: conn.id, database: db, tableName: tbl })"
                    @toggle-expand="toggleTable(conn.id, db, tbl)"
                    @open-details="emit('open-table-details', { connectionId: conn.id, database: db, tableName: tbl, subTab: $event })"
                    @context-menu-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: db, tableName: tbl }; openTableMenu($event, conn, db, tbl)"
                    @context-menu-column="openColumnMenu($event.ev, conn, db, tbl, $event.column)"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Ungrouped Connections -->
      <div v-for="conn in ungroupedConnections" :key="conn.id">
        <div
          data-nav-item
          tabindex="-1"
          class="group flex items-center justify-between px-1.5 py-1 rounded border border-transparent cursor-pointer"
          :class="activeConnectionId === conn.id ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
          @click="toggleConnection(conn)"
        >
          <span class="flex items-center gap-1.5 min-w-0">
            <ChevronDown v-if="expandedConns[conn.id]" class="w-3 h-3 flex-shrink-0 dbn-muted" />
            <ChevronRight v-else class="w-3 h-3 flex-shrink-0 dbn-muted" />
            <AppIcon name="server" size-class="w-3.5 h-3.5 flex-shrink-0 dbn-text-info" />
            <span class="truncate">{{ conn.name }}</span>
            <span class="px-1 rounded border text-[11px]" :class="envBadgeClass(conn.environment)">
              {{ conn.environment }}
            </span>
          </span>
          <span class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 flex items-center gaw-6 h-6 flex items-center justify-center rounded">
            <button
              type="button"
              aria-label="Filter visible databases"
              class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100"
              title="Filter visible databases"
              @click.stop="dbFilterConnId = dbFilterConnId === conn.id ? null : conn.id"
            >
              <AppIcon name="filter" size-class="w-3 h-3" />
            </button>
            <button type="button" aria-label="Refresh databases" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100" title="Refresh" @click.stop="loadDatabases(conn)">
              <AppIcon name="refresh" size-class="w-3 h-3" />
            </button>
            <button type="button" aria-label="Edit connection" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100" title="Edit" @click.stop="emit('edit-connection', conn)">
              <AppIcon name="edit" size-class="w-3 h-3" />
            </button>
            <button type="button" aria-label="Delete connection" class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:text-[var(--dbn-danger)]" title="Delete" @click.stop="deleteConnection(conn.id)">
              <AppIcon name="trash" size-class="w-3 h-3" />
            </button>
          </span>
        </div>

        <div
          v-if="dbFilterConnId === conn.id && (databasesByConn[conn.id]?.length ?? 0) > 0"
          class="ml-4 my-1 p-2 rounded border dbn-border dbn-elevated space-y-1 max-h-40 overflow-y-auto"
        >
          <div class="text-[11px] font-medium dbn-muted">Visible Databases</div>
          <div
            v-for="db in databasesByConn[conn.id]"
            :key="db"
            class="flex items-center gap-1.5 text-[11px]"
          >
            <AppCheckbox
              :model-value="isDbChecked(conn, db)"
              @change="toggleDbVisibility(conn, db)"
            >
              <span class="truncate">{{ db }}</span>
            </AppCheckbox>
          </div>
        </div>

        <div v-if="expandedConns[conn.id]" class="pl-3.5 space-y-px mt-0.5">
          <div v-if="loadingConn[conn.id]" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
          <div v-else-if="connError[conn.id]" class="text-[11px] dbn-text-danger px-2 py-0.5 break-words">
            {{ connError[conn.id] }}
          </div>
          <div v-for="db in visibleDatabasesFor(conn)" :key="db">
            <div
              data-nav-item
              tabindex="-1"
              class="flex items-center gap-1.5 h-6 px-1.5 rounded hover:opacity-85 cursor-pointer"
              @click="toggleDatabase(conn.id, db)"
            >
              <ChevronDown v-if="expandedDbs[`${conn.id}:${db}`]" class="w-3 h-3 dbn-muted" />
              <ChevronRight v-else class="w-3 h-3 dbn-muted" />
              <AppIcon name="database" size-class="w-3 h-3 dbn-text-violet flex-shrink-0" />
              <span class="truncate">{{ db }}</span>
            </div>

            <div v-if="expandedDbs[`${conn.id}:${db}`]" class="pl-3.5 space-y-px">
              <div v-if="loadingDb[`${conn.id}:${db}`]" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
              <ExplorerTableNode
                v-for="tbl in tablesByDb[`${conn.id}:${db}`] ?? []"
                :key="tbl"
                :connection-id="conn.id"
                :database="db"
                :table-name="tbl"
                :active="isTableActive(conn.id, db, tbl)"
                :expanded="!!expandedTables[`${conn.id}:${db}:${tbl}`]"
                :loading="!!loadingTableDetails[`${conn.id}:${db}:${tbl}`]"
                :error="tableDetailsError[`${conn.id}:${db}:${tbl}`]"
                :details="tableDetailsByKey[`${conn.id}:${db}:${tbl}`]"
                @open-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: db, tableName: tbl }; emit('open-table', { connectionId: conn.id, database: db, tableName: tbl })"
                @toggle-expand="toggleTable(conn.id, db, tbl)"
                @open-details="emit('open-table-details', { connectionId: conn.id, database: db, tableName: tbl, subTab: $event })"
                @context-menu-table="selectedExplorerNode = { kind: 'table', connectionId: conn.id, database: db, tableName: tbl }; openTableMenu($event, conn, db, tbl)"
                @context-menu-column="openColumnMenu($event.ev, conn, db, tbl, $event.column)"
              />
            </div>
          </div>
        </div>
      </div>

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
  </aside>
</template>
