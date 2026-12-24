<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { Activity, ArrowDown, ArrowUp, BookOpen, Check, ClipboardCopy, Copy, Download, Expand, Loader2, MessageSquareCode, Minus, RefreshCw, RotateCcw, Search, Sparkles, Square, Wrench, WrapText, X } from "lucide-vue-next";
import {
  api,
  type BackgroundJob,
  type ConnectionConfig,
  type ConnectionGroup,
  type QueryResult,
  type SavedQuery,
  type SnapshotSummary,
  type SystemVersionInfo,
  type TaskKind,
  type TransactionStatus,
  type UpdateCheckResult,
} from "./lib/api";
import AppIcon from "./components/ui/AppIcon.vue";
import AppSelect, { type SelectOption } from "./components/ui/AppSelect.vue";
import QuickSearchModal, { type QuickSearchMode } from "./components/ui/QuickSearchModal.vue";
import DockPanelHost from "./components/layout/DockPanelHost.vue";
import PanelHeaderActions from "./components/layout/PanelHeaderActions.vue";
import ConnectionDialog from "./features/connections/ConnectionDialog.vue";
import DriverManagerDialog from "./features/connections/DriverManagerDialog.vue";
import ActiveConnectionsPanel from "./features/connections/ActiveConnectionsPanel.vue";
import FloatingProgressPanel from "./features/connections/FloatingProgressPanel.vue";
import ProdConfirmDialog from "./features/connections/ProdConfirmDialog.vue";
import ToolsPopupPanel from "./features/tools/ToolsPopupPanel.vue";
import DatabaseExplorerSidebar from "./features/explorer/DatabaseExplorerSidebar.vue";
import ExcelImportDialog from "./features/explorer/ExcelImportDialog.vue";
import TableTransferDialog, { type TransferSourceSpec } from "./features/explorer/TableTransferDialog.vue";
import TablePreviewTab from "./features/explorer/TablePreviewTab.vue";
import TableDetailsTab from "./features/explorer/TableDetailsTab.vue";
import SqlFilesSidebar from "./features/files/SqlFilesSidebar.vue";
import QueriesSidebar from "./features/query/QueriesSidebar.vue";
import SqlCodeEditor from "./features/editor/SqlCodeEditor.vue";
import NotebooksSidebar from "./features/notebook/NotebooksSidebar.vue";
import NotebookPageView from "./features/notebook/NotebookPageView.vue";
import SnapshotsSidebar from "./features/notebook/SnapshotsSidebar.vue";
import SnapshotAnalyticsTab from "./features/notebook/SnapshotAnalyticsTab.vue";
import AppearanceDialog from "./features/settings/AppearanceDialog.vue";
import UpdateDialog from "./features/settings/UpdateDialog.vue";
import { useTheme } from "./composables/useTheme";
import { useWorkspaceLayout, type PanelId } from "./composables/useWorkspaceLayout";
import { useSchemaCache } from "./features/editor/useSchemaCache";
import { classifySqlRiskClient } from "./features/editor/sqlStatements";

const {
  panels,
  zoneSizes,
  draggingPanelId,
  panelsInZone,
  isPanelVisible,
  togglePanel,
  movePanelToZone,
  setZoneSize,
  startDrag,
  endDrag,
  hydrateLayout,
} = useWorkspaceLayout();

interface OpenTab {
  id: string;
  kind: "query" | "table" | "table-details" | "notebook-page" | "snapshot";
  title: string;
  connectionId: string;
  database?: string;
  tableName?: string;
  savedQueryId?: string;
  notebookPageId?: string;
  snapshotId?: string;
  snapshotSubTab?: "data" | "group" | "chart" | "compare" | "stats";
  tableDetailSubTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl";
  diaryMode?: boolean;
  sql?: string;
  filePath?: string;
  result?: QueryResult | null;
  error?: string | null;
  running?: boolean;
  activeQueryId?: string;
  abortController?: AbortController;
}

const groups = ref<ConnectionGroup[]>([]);
const connections = ref<ConnectionConfig[]>([]);
const savedQueries = ref<SavedQuery[]>([]);
const activeConnectionId = ref<string>(localStorage.getItem("dbnote.activeConnectionId.v1") || "");

const explorerRef = ref<InstanceType<typeof DatabaseExplorerSidebar> | null>(null);
const notebooksRef = ref<InstanceType<typeof NotebooksSidebar> | null>(null);
const sqlFilesRef = ref<InstanceType<typeof SqlFilesSidebar> | null>(null);
const activeConnectionsRef = ref<InstanceType<typeof ActiveConnectionsPanel> | null>(null);
const snapshotsRef = ref<InstanceType<typeof SnapshotsSidebar> | null>(null);
const queryEditorRef = ref<InstanceType<typeof SqlCodeEditor> | null>(null);
const resultFilter = ref("");
const resultSortCol = ref<number | null>(null);
const resultSortDir = ref<"asc" | "desc">("asc");
const { getCached: getCachedSchema, ensureSchema: ensureCachedSchema } = useSchemaCache();

const filteredResultRows = computed(() => {
  const res = activeTab.value?.result;
  if (!res) return [];
  const q = resultFilter.value.trim().toLowerCase();
  let rows = q
    ? res.rows.filter((r) => r.some((c) => c !== null && c !== undefined && String(c).toLowerCase().includes(q)))
    : res.rows;
  if (resultSortCol.value !== null) {
    const idx = resultSortCol.value;
    rows = [...rows].sort((a, b) => {
      const av = a[idx];
      const bv = b[idx];
      const an = Number(av);
      const bn = Number(bv);
      const cmp =
        av !== null && bv !== null && av !== "" && bv !== "" && Number.isFinite(an) && Number.isFinite(bn)
          ? an - bn
          : String(av ?? "").localeCompare(String(bv ?? ""));
      return resultSortDir.value === "asc" ? cmp : -cmp;
    });
  }
  return rows;
});

function toggleResultSort(colIdx: number) {
  if (resultSortCol.value === colIdx) {
    resultSortDir.value = resultSortDir.value === "asc" ? "desc" : "asc";
  } else {
    resultSortCol.value = colIdx;
    resultSortDir.value = "asc";
  }
}

function exportQueryResult(format: "csv" | "json") {
  const res = activeTab.value?.result;
  if (!res) return;
  const rows = filteredResultRows.value;
  let content = "";
  let mime = "text/plain;charset=utf-8";
  if (format === "csv") {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    content = [res.columns.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
    mime = "text/csv;charset=utf-8";
  } else {
    const records = rows.map((r) => {
      const obj: Record<string, unknown> = {};
      res.columns.forEach((c, i) => {
        obj[c] = r[i] ?? null;
      });
      return obj;
    });
    content = JSON.stringify(records, null, 2);
    mime = "application/json;charset=utf-8";
  }
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `query-result.${format}`;
  a.click();
  URL.revokeObjectURL(url);
}
const txStatusByConn = reactive<Record<string, TransactionStatus>>({});

const OPEN_TABS_KEY = "dbnote.openTabs.v1";
const ACTIVE_TAB_KEY = "dbnote.activeTabId.v1";
const ACTIVE_CONN_KEY = "dbnote.activeConnectionId.v1";

function loadPersistedTabs(): OpenTab[] {
  try {
    const raw = localStorage.getItem(OPEN_TABS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as OpenTab[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

const tabs = ref<OpenTab[]>(loadPersistedTabs());
const activeTabId = ref<string | null>(localStorage.getItem(ACTIVE_TAB_KEY) || (tabs.value[0]?.id ?? null));

watch(
  tabs,
  (list) => {
    try {
      const serializable = list.map((t) => ({
        id: t.id,
        kind: t.kind,
        title: t.title,
        connectionId: t.connectionId,
        database: t.database,
        tableName: t.tableName,
        savedQueryId: t.savedQueryId,
        notebookPageId: t.notebookPageId,
        snapshotId: t.snapshotId,
        snapshotSubTab: t.snapshotSubTab,
        tableDetailSubTab: t.tableDetailSubTab,
        diaryMode: t.diaryMode,
        sql: t.sql,
        filePath: t.filePath,
      }));
      localStorage.setItem(OPEN_TABS_KEY, JSON.stringify(serializable));
    } catch {
      // ignore storage quota errors
    }
  },
  { deep: true },
);

const tabElRefs = new Map<string, HTMLElement>();

function setTabElRef(id: string, el: unknown) {
  if (el instanceof HTMLElement) {
    tabElRefs.set(id, el);
  } else {
    tabElRefs.delete(id);
  }
}

watch(activeTabId, async (id) => {
  if (id) localStorage.setItem(ACTIVE_TAB_KEY, id);
  else localStorage.removeItem(ACTIVE_TAB_KEY);
  if (id) {
    await nextTick();
    tabElRefs.get(id)?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
  }
});

watch(activeConnectionId, (cid) => {
  if (cid) localStorage.setItem(ACTIVE_CONN_KEY, cid);
  else localStorage.removeItem(ACTIVE_CONN_KEY);
});

const connDialogOpen = ref(false);
const editingConn = ref<ConnectionConfig | null>(null);
const driversDialogOpen = ref(false);
const appearanceDialogOpen = ref(false);
const updateDialogOpen = ref(false);
const systemInfo = ref<SystemVersionInfo | null>(null);
const availableUpdate = ref<UpdateCheckResult | null>(null);
const excelImportOpen = ref(false);
const excelImportConnId = ref<string | undefined>(undefined);
const excelImportDb = ref<string | undefined>(undefined);
const quickSearchOpen = ref(false);
const quickSearchMode = ref<QuickSearchMode>("table");
const copiedTable = ref<{ connectionId: string; database?: string; tableName: string } | null>(null);
const toolsPopupOpen = ref(false);
const draftJobFromProgress = ref<{ kind: TaskKind; title: string; config: Record<string, unknown> } | null>(null);
const floatingProgressOpen = ref(false);
const runningJobsCount = ref(0);
const floatingProgressRef = ref<InstanceType<typeof FloatingProgressPanel> | null>(null);
const copiedTableWithName = computed(() => {
  if (!copiedTable.value) return null;
  const conn = connections.value.find((c) => c.id === copiedTable.value?.connectionId);
  return {
    ...copiedTable.value,
    connectionName: conn?.name,
  };
});
const transferOpen = ref(false);
const transferSource = ref<TransferSourceSpec | null>(null);
const transferTargetConnId = ref<string | undefined>(undefined);
const transferTargetDb = ref<string | undefined>(undefined);
const prodConfirm = ref<{
  open: boolean;
  connectionId: string;
  connectionName: string;
  database?: string;
  sql: string;
  risk: "write" | "destructive";
}>({ open: false, connectionId: "", connectionName: "", sql: "", risk: "write" });

function handleCopyTable(payload: { connectionId: string; database?: string; tableName: string }) {
  copiedTable.value = payload;
  const fq = payload.database ? `${payload.database}.${payload.tableName}` : payload.tableName;
  void navigator.clipboard?.writeText(fq).catch(() => undefined);
}

function openPasteTable(payload: { targetConnectionId: string; targetDatabase?: string }) {
  if (!copiedTable.value) return;
  const src = copiedTable.value;
  const srcConn = connections.value.find((c) => c.id === src.connectionId)?.name ?? "Source";
  transferSource.value = {
    kind: "table",
    title: `Paste Table: ${srcConn} · ${src.database ? `${src.database}.` : ""}${src.tableName}`,
    sourceConnectionId: src.connectionId,
    sourceDatabase: src.database,
    sourceTable: src.tableName,
    columns: [],
    rows: [],
  };
  transferTargetConnId.value = payload.targetConnectionId;
  transferTargetDb.value = payload.targetDatabase;
  transferOpen.value = true;
}

function openExportRowsToTable(payload: {
  columns: string[];
  rows: unknown[][];
  connectionId?: string | null;
  database?: string | null;
}) {
  transferSource.value = {
    kind: "rows",
    title: `Export Query Result (${payload.rows.length.toLocaleString()} rows)`,
    columns: payload.columns,
    rows: payload.rows,
  };
  transferTargetConnId.value = payload.connectionId || activeConnectionId.value || undefined;
  transferTargetDb.value = payload.database || undefined;
  transferOpen.value = true;
}

function openQuickSearch(mode: QuickSearchMode) {
  quickSearchMode.value = mode;
  quickSearchOpen.value = true;
}

function handleGlobalShortcut(ev: KeyboardEvent) {
  if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
  const key = ev.key.toLowerCase();
  if (ev.shiftKey && key === "f") {
    ev.preventDefault();
    openQuickSearch("content");
    return;
  }
  if (ev.shiftKey) return;
  if (key === "t") {
    ev.preventDefault();
    openQuickSearch("table");
  } else if (key === "q") {
    ev.preventDefault();
    openQuickSearch("query");
  } else if (key === "n") {
    ev.preventDefault();
    openQuickSearch("notebook");
  } else if (key === "f") {
    const insideEditor = ev.target instanceof Element && Boolean(ev.target.closest(".cm-editor"));
    if (!insideEditor) {
      ev.preventDefault();
      openQuickSearch("file");
    }
  }
}

function openExcelImport(connectionId?: string, database?: string) {
  excelImportConnId.value = connectionId || activeConnectionId.value || undefined;
  excelImportDb.value = database;
  excelImportOpen.value = true;
}

const hasDesktopControls = ref(false);
const isMaximized = ref(false);

function detectDesktopControls() {
  const apiBridge = (window as unknown as { pywebview?: { api?: Record<string, unknown> } }).pywebview?.api;
  hasDesktopControls.value = !!apiBridge;
}

function windowMinimize() {
  (window as unknown as { pywebview?: { api?: { minimize?: () => void } } }).pywebview?.api?.minimize?.();
}

async function windowToggleMaximize() {
  const fn = (window as unknown as { pywebview?: { api?: { toggle_maximize?: () => Promise<boolean> } } }).pywebview?.api
    ?.toggle_maximize;
  if (fn) {
    isMaximized.value = await fn();
  }
}

function windowClose() {
  (window as unknown as { pywebview?: { api?: { close?: () => void } } }).pywebview?.api?.close?.();
}

function handleTitlebarMouseDown(event: MouseEvent) {
  if (event.button !== 0 || event.detail >= 2) return;
  const target = event.target as HTMLElement | null;
  if (target?.closest("button")) return;
  (window as unknown as { pywebview?: { api?: { start_drag?: () => void } } }).pywebview?.api?.start_drag?.();
}

const activeTab = computed(() => tabs.value.find((t) => t.id === activeTabId.value) ?? tabs.value[0] ?? null);

const activeExplorerTable = computed(() => {
  const t = activeTab.value;
  if (!t || (t.kind !== "table" && t.kind !== "table-details") || !t.tableName || !t.connectionId) {
    return null;
  }
  return {
    connectionId: t.connectionId,
    database: t.database,
    tableName: t.tableName,
  };
});

const activeConnection = computed(
  () =>
    connections.value.find(
      (c) => c.id === ((activeTab.value?.connectionId || activeConnectionId.value) ?? ""),
    ) ?? null,
);

const connectionOptions = computed<SelectOption<string>[]>(() => [
  { value: "", label: "Select server..." },
  ...connections.value.map((c) => ({ value: c.id, label: c.name, hint: c.driver })),
]);

const activeDatabaseOptions = computed<SelectOption<string>[]>(() => {
  const cid = activeTab.value?.connectionId || activeConnectionId.value;
  if (!cid) return [{ value: "", label: "No database" }];
  const cached = getCachedSchema(cid);
  const dbs = cached?.databases ?? [];
  return [{ value: "", label: "Select database..." }, ...dbs.map((d) => ({ value: d, label: d }))];
});

function onSelectQueryServer(cid: string) {
  if (!activeTab.value) return;
  activeTab.value.connectionId = cid;
  const conn = connections.value.find((c) => c.id === cid);
  activeTab.value.database = conn?.database || "";
  void ensureCachedSchema(cid, activeTab.value.database || undefined);
}

const activeTx = computed<TransactionStatus | null>(() => {
  const cid = activeTab.value?.connectionId || activeConnectionId.value;
  return cid ? (txStatusByConn[cid] ?? null) : null;
});

async function refresh() {
  const [connData, queryList] = await Promise.all([api.listConnections(), api.listQueries()]);
  groups.value = connData.groups;
  connections.value = connData.connections;
  savedQueries.value = queryList;
  if ((!activeConnectionId.value || !connections.value.some((c) => c.id === activeConnectionId.value)) && connections.value.length > 0) {
    activeConnectionId.value = connections.value[0].id;
  }
  if (activeTabId.value && !tabs.value.some((t) => t.id === activeTabId.value)) {
    activeTabId.value = tabs.value[0]?.id ?? null;
  }
}

async function createNewQuery(opts?: { connectionId?: string; database?: string; sql?: string }) {
  const ts = new Date().toISOString();
  const id = crypto.randomUUID();
  const title = `Query ${savedQueries.value.length + 1}`;
  const created = await api.saveQuery({
    id,
    title,
    sql: opts?.sql ?? "SELECT 1;",
    connectionId: opts?.connectionId ?? (activeConnectionId.value || null),
    database: opts?.database ?? null,
    createdAt: ts,
    updatedAt: ts,
  });
  savedQueries.value.unshift(created);
  openSavedQueryTab(created);
}

function openSavedQueryTab(q: SavedQuery) {
  const existing = tabs.value.find((t) => t.kind === "query" && t.savedQueryId === q.id);
  if (existing) {
    activeTabId.value = existing.id;
    return;
  }
  const tabId = `query-${q.id}`;
  tabs.value.push({
    id: tabId,
    kind: "query",
    title: q.title,
    connectionId: q.connectionId ?? activeConnectionId.value,
    database: q.database ?? "",
    savedQueryId: q.id,
    sql: q.sql,
    result: null,
    error: null,
  });
  activeTabId.value = tabId;
}

async function deleteSavedQuery(id: string) {
  await api.deleteQuery(id);
  savedQueries.value = savedQueries.value.filter((q) => q.id !== id);
  const openTab = tabs.value.find((t) => t.savedQueryId === id);
  if (openTab) closeTab(openTab.id);
}

async function persistActiveSavedQuery(tab: OpenTab) {
  if (tab.kind !== "query" || !tab.savedQueryId) return;
  const existing = savedQueries.value.find((q) => q.id === tab.savedQueryId);
  const now = new Date().toISOString();
  const saved = await api.saveQuery({
    id: tab.savedQueryId,
    title: tab.title.trim() || "Untitled Query",
    sql: tab.sql ?? "",
    connectionId: tab.connectionId || null,
    database: tab.database || null,
    createdAt: existing?.createdAt ?? now,
    updatedAt: now,
  });
  savedQueries.value = [saved, ...savedQueries.value.filter((q) => q.id !== saved.id)];
}

function openNotebookPageTab(payload: { pageId: string; title: string; diaryMode: boolean }) {
  const existing = tabs.value.find((t) => t.kind === "notebook-page" && t.notebookPageId === payload.pageId);
  if (existing) {
    activeTabId.value = existing.id;
    return;
  }
  const tabId = `nb-${payload.pageId}`;
  tabs.value.push({
    id: tabId,
    kind: "notebook-page",
    title: payload.title,
    connectionId: "",
    notebookPageId: payload.pageId,
    diaryMode: payload.diaryMode,
  });
  activeTabId.value = tabId;
}

function closeNotebookPageTab(pageId: string) {
  const tab = tabs.value.find((t) => t.kind === "notebook-page" && t.notebookPageId === pageId);
  if (tab) closeTab(tab.id);
}

function updateNotebookPageTabTitle(payload: { pageId: string; title: string }) {
  const tab = tabs.value.find((t) => t.kind === "notebook-page" && t.notebookPageId === payload.pageId);
  if (tab) tab.title = payload.title;
}

function openTableTab(payload: { connectionId: string; database?: string; tableName: string }) {
  const existing = tabs.value.find(
    (t) =>
      t.kind === "table" &&
      t.connectionId === payload.connectionId &&
      t.database === payload.database &&
      t.tableName === payload.tableName,
  );
  if (existing) {
    activeTabId.value = existing.id;
    return;
  }
  const id = `table-${crypto.randomUUID()}`;
  tabs.value.push({
    id,
    kind: "table",
    title: payload.database ? `${payload.database}.${payload.tableName}` : payload.tableName,
    connectionId: payload.connectionId,
    database: payload.database,
    tableName: payload.tableName,
  });
  activeTabId.value = id;
}

function openTableDetailsTab(payload: {
  connectionId: string;
  database?: string;
  tableName: string;
  subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl";
}) {
  const existing = tabs.value.find(
    (t) =>
      t.kind === "table" &&
      t.connectionId === payload.connectionId &&
      t.database === payload.database &&
      t.tableName === payload.tableName,
  );
  if (existing) {
    existing.tableDetailSubTab = payload.subTab ?? "columns";
    activeTabId.value = existing.id;
    return;
  }
  const id = `table-${crypto.randomUUID()}`;
  tabs.value.push({
    id,
    kind: "table",
    title: payload.database ? `${payload.database}.${payload.tableName}` : payload.tableName,
    connectionId: payload.connectionId,
    database: payload.database,
    tableName: payload.tableName,
    tableDetailSubTab: payload.subTab ?? "columns",
  });
  activeTabId.value = id;
}

function openSnapshotTab(payload: {
  snapshot: SnapshotSummary;
  tab?: "data" | "group" | "chart" | "compare" | "stats";
}) {
  const existing = tabs.value.find((t) => t.kind === "snapshot" && t.snapshotId === payload.snapshot.id);
  if (existing) {
    if (payload.tab) existing.snapshotSubTab = payload.tab;
    activeTabId.value = existing.id;
    return;
  }
  const id = `snapshot-${payload.snapshot.id}`;
  tabs.value.push({
    id,
    kind: "snapshot",
    title: `Snapshot: ${payload.snapshot.pageTitle} · ${payload.snapshot.blockTitle}`,
    connectionId: payload.snapshot.connectionId || "",
    snapshotId: payload.snapshot.id,
    snapshotSubTab: payload.tab ?? "data",
  });
  activeTabId.value = id;
}

function openSqlFileTab(payload: { path: string; content: string }) {
  const existing = tabs.value.find((t) => t.kind === "query" && t.filePath === payload.path);
  if (existing) {
    existing.sql = payload.content;
    activeTabId.value = existing.id;
    return;
  }
  const id = `file-${crypto.randomUUID()}`;
  const name = payload.path.split("/").pop() || payload.path;
  tabs.value.push({
    id,
    kind: "query",
    title: name,
    connectionId: activeConnectionId.value,
    database: "",
    sql: payload.content,
    filePath: payload.path,
    result: null,
    error: null,
  });
  activeTabId.value = id;
}

function closeTab(id: string) {
  const idx = tabs.value.findIndex((t) => t.id === id);
  tabs.value = tabs.value.filter((t) => t.id !== id);
  if (activeTabId.value === id) {
    activeTabId.value = tabs.value[Math.max(0, idx - 1)]?.id ?? null;
  }
}

async function runQueryTab(overrideSql?: string, confirmedAllowDestructive = false, skipProdPrompt = false) {
  const tab = activeTab.value;
  if (!tab || tab.kind !== "query" || tab.running) return;
  const cid = tab.connectionId || activeConnectionId.value;
  if (!cid) {
    tab.error = "Select a connection first.";
    return;
  }
  const sqlToRun = overrideSql ?? tab.sql ?? "";
  const conn = connections.value.find((c) => c.id === cid);
  if (!skipProdPrompt && conn?.environment === "prod") {
    const risk = classifySqlRiskClient(sqlToRun, conn.driver);
    if (risk !== "read") {
      prodConfirm.value = {
        open: true,
        connectionId: cid,
        connectionName: conn.name,
        database: tab.database,
        sql: sqlToRun,
        risk,
      };
      return;
    }
  }

  const queryId = crypto.randomUUID();
  const controller = new AbortController();
  tab.running = true;
  tab.activeQueryId = queryId;
  tab.abortController = controller;
  tab.error = null;
  await persistActiveSavedQuery(tab);
  try {
    tab.result = await api.executeQuery(cid, sqlToRun, confirmedAllowDestructive, tab.database, {
      queryId,
      signal: controller.signal,
    });
    txStatusByConn[cid] = await api.getTxStatus(cid);
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      tab.error = "Query cancelled.";
    } else {
      tab.error = err instanceof Error ? err.message : String(err);
    }
  } finally {
    tab.running = false;
    tab.activeQueryId = undefined;
    tab.abortController = undefined;
  }
}

async function cancelQueryTab() {
  const tab = activeTab.value;
  if (!tab || tab.kind !== "query" || !tab.running) return;
  const qid = tab.activeQueryId;
  tab.abortController?.abort();
  if (qid) {
    await api.cancelQuery(qid).catch(() => undefined);
  }
}

async function toggleManualTx() {
  const cid = activeTab.value?.connectionId || activeConnectionId.value;
  if (!cid) return;
  const current = txStatusByConn[cid];
  if (current?.inTransaction) {
    txStatusByConn[cid] = await api.commitTx(cid);
  } else {
    txStatusByConn[cid] = await api.beginTx(cid);
  }
}

async function commitManualTx() {
  const cid = activeTab.value?.connectionId || activeConnectionId.value;
  if (!cid) return;
  txStatusByConn[cid] = await api.commitTx(cid);
}

async function rollbackManualTx() {
  const cid = activeTab.value?.connectionId || activeConnectionId.value;
  if (!cid) return;
  txStatusByConn[cid] = await api.rollbackTx(cid);
}

async function saveCurrentSqlFile() {
  const tab = activeTab.value;
  if (!tab || tab.kind !== "query") return;
  if (tab.savedQueryId) {
    await persistActiveSavedQuery(tab);
  }
  const targetPath = tab.filePath || `${tab.title.replace(/\s+/g, "_")}.sql`;
  await api.saveSqlFile(targetPath, tab.sql ?? "");
  tab.filePath = targetPath;
  await sqlFilesRef.value?.refresh();
}

const railPanels: Array<{
  id: PanelId;
  icon: "database" | "query" | "notebook" | "sql-files" | "activity" | "camera";
  title: string;
  activeColor: string;
}> = [
  { id: "explorer", icon: "database", title: "Connections & Database Explorer", activeColor: "text-sky-400" },
  { id: "queries", icon: "query", title: "Saved Queries", activeColor: "text-cyan-400" },
  { id: "notebooks", icon: "notebook", title: "Notebooks & Diary", activeColor: "text-indigo-400" },
  { id: "sql-files", icon: "sql-files", title: "File Explorer", activeColor: "text-amber-400" },
  { id: "snapshots", icon: "camera", title: "Snapshots & Data Analytics", activeColor: "text-pink-400" },
  { id: "active-connections", icon: "activity", title: "Active Sessions & Pool Guard", activeColor: "text-emerald-400" },
];

const explorerExpandedConns = ref<string[]>([]);
const explorerExpandedDbs = ref<string[]>([]);
let workspaceHydrated = false;
let workspaceSaveTimer: ReturnType<typeof setTimeout> | null = null;

function handleExplorerExpandedChange(payload: { conns: string[]; dbs: string[] }) {
  explorerExpandedConns.value = payload.conns;
  explorerExpandedDbs.value = payload.dbs;
  scheduleWorkspaceSave();
}

const {
  themeMode,
  grayScale,
  accentColor,
  iconTheme,
  radiusPreset,
  khmerFont,
  generalFont,
  consoleFont,
  exportThemeState,
  hydrateThemeState,
} = useTheme();

function serializeTabsForWorkspace() {
  return tabs.value.map((t) => ({
    id: t.id,
    kind: t.kind,
    title: t.title,
    connectionId: t.connectionId,
    database: t.database,
    tableName: t.tableName,
    savedQueryId: t.savedQueryId,
    notebookPageId: t.notebookPageId,
    snapshotId: t.snapshotId,
    snapshotSubTab: t.snapshotSubTab,
    tableDetailSubTab: t.tableDetailSubTab,
    diaryMode: t.diaryMode,
    sql: t.sql,
    filePath: t.filePath,
  }));
}

function buildWorkspacePayload() {
  return {
    tabs: serializeTabsForWorkspace(),
    activeTabId: activeTabId.value,
    activeConnectionId: activeConnectionId.value || null,
    layoutPanels: panels.map((p) => ({ id: p.id, visible: p.visible, zone: p.zone, weight: p.weight })),
    layoutSizes: { ...zoneSizes },
    explorerExpandedConns: [...explorerExpandedConns.value],
    explorerExpandedDbs: [...explorerExpandedDbs.value],
    theme: exportThemeState(),
  };
}

function scheduleWorkspaceSave() {
  if (!workspaceHydrated) return;
  if (workspaceSaveTimer) clearTimeout(workspaceSaveTimer);
  workspaceSaveTimer = setTimeout(() => {
    void api.saveWorkspace(buildWorkspacePayload()).catch(() => undefined);
  }, 400);
}

function flushWorkspaceSave() {
  if (!workspaceHydrated) return;
  if (workspaceSaveTimer) {
    clearTimeout(workspaceSaveTimer);
    workspaceSaveTimer = null;
  }
  try {
    void fetch("/api/workspace", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildWorkspacePayload()),
      keepalive: true,
    });
  } catch {
    // ignore unload errors
  }
}

watch(
  [tabs, activeTabId, activeConnectionId, panels, zoneSizes, themeMode, grayScale, accentColor, iconTheme, radiusPreset, khmerFont, generalFont, consoleFont],
  () => {
    scheduleWorkspaceSave();
  },
  { deep: true },
);

onMounted(async () => {
  detectDesktopControls();
  window.addEventListener("pywebviewready", detectDesktopControls);
  window.addEventListener("keydown", handleGlobalShortcut, true);
  window.addEventListener("beforeunload", flushWorkspaceSave);
  await refresh().catch(() => undefined);
  try {
    const ws = await api.getWorkspace();
    if (ws.theme && Object.keys(ws.theme).length > 0) {
      hydrateThemeState(ws.theme);
    }
    if (ws.layoutPanels.length > 0 || Object.keys(ws.layoutSizes).length > 0) {
      hydrateLayout(ws.layoutPanels, ws.layoutSizes);
    }
    if (ws.tabs.length > 0) {
      tabs.value = ws.tabs as unknown as OpenTab[];
    }
    if (ws.activeTabId) {
      activeTabId.value = ws.activeTabId;
    }
    if (ws.activeConnectionId) {
      activeConnectionId.value = ws.activeConnectionId;
    }
    explorerExpandedConns.value = ws.explorerExpandedConns ?? [];
    explorerExpandedDbs.value = ws.explorerExpandedDbs ?? [];
    await nextTick();
    if (explorerExpandedConns.value.length > 0 || explorerExpandedDbs.value.length > 0) {
      void explorerRef.value?.hydrateExpanded(explorerExpandedConns.value, explorerExpandedDbs.value);
    }
  } catch {
    // fallback to localStorage defaults
  } finally {
    workspaceHydrated = true;
  }
  api.getSystemVersion().then((info) => {
    systemInfo.value = info;
  }).catch(() => undefined);
  const savedCh = (localStorage.getItem("dbnote.updateChannel") as "beta" | "stable") || "beta";
  api.checkForUpdate(savedCh).then((res) => {
    if (res.updateAvailable) availableUpdate.value = res;
  }).catch(() => undefined);
});

onBeforeUnmount(() => {
  flushWorkspaceSave();
  window.removeEventListener("beforeunload", flushWorkspaceSave);
  window.removeEventListener("keydown", handleGlobalShortcut, true);
});
</script>

<template>
  <div class="flex flex-col h-screen w-screen overflow-hidden dbn-canvas">
    <!-- Custom Frameless Titlebar (uses native Win32 drag for Aero Snap) -->
    <header
      class="h-9 border-b dbn-border pl-3 flex items-center justify-between dbn-rail flex-shrink-0 select-none"
      @mousedown="handleTitlebarMouseDown"
      @dblclick="windowToggleMaximize"
    >
      <div class="flex items-center gap-2 pointer-events-none">
        <div
          class="w-5 h-5 rounded flex items-center justify-center shadow-sm"
          style="background-color: var(--dbn-accent)"
        >
          <BookOpen class="w-3 h-3 text-white" />
        </div>
        <span class="text-xs font-semibold tracking-tight">DBNote</span>
        <span class="text-[10px] font-mono px-1.5 py-0.5 rounded dbn-elevated border dbn-border dbn-muted">
          v{{ systemInfo?.version || "0.2.0-beta.1" }}
        </span>
      </div>

      <div v-if="hasDesktopControls" class="flex items-center h-full">
        <button
          type="button"
          class="h-full w-11 flex items-center justify-center dbn-muted hover:opacity-100 hover:bg-white/10 transition-colors"
          title="Minimize"
          @click.stop="windowMinimize"
          @dblclick.stop
        >
          <Minus class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          class="h-full w-11 flex items-center justify-center dbn-muted hover:opacity-100 hover:bg-white/10 transition-colors"
          :title="isMaximized ? 'Restore' : 'Maximize'"
          @click.stop="windowToggleMaximize"
          @dblclick.stop
        >
          <Copy v-if="isMaximized" class="w-3 h-3" />
          <Square v-else class="w-3 h-3" />
        </button>
        <button
          type="button"
          class="h-full w-11 flex items-center justify-center dbn-muted hover:bg-rose-600 hover:text-white transition-colors"
          title="Close"
          @click.stop="windowClose"
          @dblclick.stop
        >
          <X class="w-3.5 h-3.5" />
        </button>
      </div>
    </header>

    <!-- Main Dockable Workbench -->
    <div class="flex flex-1 min-h-0 overflow-hidden">
      <!-- Far-Left Activity Rail (Pure Panel Toggles) -->
      <nav class="w-11 flex-shrink-0 border-r dbn-border dbn-rail flex flex-col items-center justify-between py-2.5">
        <div class="flex flex-col items-center gap-2">
          <button
            v-for="item in railPanels"
            :key="item.id"
            type="button"
            class="w-8 h-8 rounded-md flex items-center justify-center transition-all"
            :class="
              isPanelVisible(item.id)
                ? `${item.activeColor} dbn-elevated border dbn-border opacity-100`
                : 'dbn-muted opacity-40 hover:opacity-75'
            "
            :title="item.title"
            @click="togglePanel(item.id)"
          >
            <AppIcon :name="item.icon" />
          </button>
        </div>

        <div class="flex flex-col items-center gap-2">
          <button
            type="button"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-muted hover:opacity-90"
            title="Tools &amp; Automation Hub"
            @click="toolsPopupOpen = true"
          >
            <Wrench class="w-4 h-4 text-amber-400" />
          </button>
          <button
            type="button"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-muted hover:opacity-90"
            title="Appearance & Icon Themes"
            @click="appearanceDialogOpen = true"
          >
            <AppIcon name="palette" />
          </button>
          <button
            type="button"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-muted hover:opacity-90"
            title="Driver Manager"
            @click="driversDialogOpen = true"
          >
            <AppIcon name="drivers" />
          </button>
        </div>
      </nav>

      <!-- Outer Column + Bottom Dock Wrapper -->
      <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
        <div class="flex-1 flex min-w-0 min-h-0 overflow-hidden">
          <!-- Zone: LEFT -->
          <DockPanelHost
            zone="left"
            :panels="panelsInZone('left')"
            :size="zoneSizes.left"
            :dragging-panel-id="draggingPanelId"
            @start-drag="startDrag"
            @end-drag="endDrag"
            @drop-zone="movePanelToZone(draggingPanelId!, $event)"
            @close-panel="togglePanel"
            @resize="setZoneSize('left', $event)"
          >
            <template #actions="{ panelId }">
              <PanelHeaderActions
                :panel-id="panelId"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                @new-group="explorerRef?.toggleNewGroup()"
                @new-connection="editingConn = null; connDialogOpen = true"
                @new-query="createNewQuery"
                @new-notebook="notebooksRef?.toggleCreateNotebook()"
                @attach-folder="sqlFilesRef?.attachFolder()"
                @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
                @new-sql-file="sqlFilesRef?.toggleCreate('file')"
                @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
              />
            </template>
            <template #default="{ panelId }">
              <DatabaseExplorerSidebar
                v-if="panelId === 'explorer'"
                ref="explorerRef"
                :groups="groups"
                :connections="connections"
                :active-connection-id="activeConnectionId"
                :copied-table="copiedTable"
                :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
                @new-connection="editingConn = null; connDialogOpen = true"
                @edit-connection="editingConn = $event; connDialogOpen = true"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport($event.connectionId, $event.database)"
                @new-query="createNewQuery($event)"
                @open-table="openTableTab"
                @open-table-details="openTableDetailsTab"
                @copy-table="handleCopyTable"
                @paste-table="openPasteTable"
                @refresh="refresh"
              />
              <QueriesSidebar
                v-else-if="panelId === 'queries'"
                :queries="savedQueries"
                :connections="connections"
                :active-query-id="activeTab?.savedQueryId ?? null"
                @open-query="openSavedQueryTab"
                @new-query="createNewQuery"
                @delete-query="deleteSavedQuery"
              />
              <NotebooksSidebar
                v-else-if="panelId === 'notebooks'"
                ref="notebooksRef"
                :connections="connections"
                :active-page-id="activeTab?.notebookPageId ?? null"
                @open-page="openNotebookPageTab"
                @page-deleted="closeNotebookPageTab"
              />
              <SqlFilesSidebar
                v-else-if="panelId === 'sql-files'"
                ref="sqlFilesRef"
                @open-file="openSqlFileTab"
              />
              <ActiveConnectionsPanel
                v-else-if="panelId === 'active-connections'"
                ref="activeConnectionsRef"
              />
              <SnapshotsSidebar
                v-else-if="panelId === 'snapshots'"
                ref="snapshotsRef"
                @open-snapshot="openSnapshotTab($event)"
              />
            </template>
          </DockPanelHost>

          <!-- Zone: INNER-LEFT -->
          <DockPanelHost
            zone="inner-left"
            :panels="panelsInZone('inner-left')"
            :size="zoneSizes['inner-left']"
            :dragging-panel-id="draggingPanelId"
            @start-drag="startDrag"
            @end-drag="endDrag"
            @drop-zone="movePanelToZone(draggingPanelId!, $event)"
            @close-panel="togglePanel"
            @resize="setZoneSize('inner-left', $event)"
          >
            <template #actions="{ panelId }">
              <PanelHeaderActions
                :panel-id="panelId"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                @new-group="explorerRef?.toggleNewGroup()"
                @new-connection="editingConn = null; connDialogOpen = true"
                @new-query="createNewQuery"
                @new-notebook="notebooksRef?.toggleCreateNotebook()"
                @attach-folder="sqlFilesRef?.attachFolder()"
                @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
                @new-sql-file="sqlFilesRef?.toggleCreate('file')"
                @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
              />
            </template>
            <template #default="{ panelId }">
              <DatabaseExplorerSidebar
                v-if="panelId === 'explorer'"
                ref="explorerRef"
                :groups="groups"
                :connections="connections"
                :active-connection-id="activeConnectionId"
                :copied-table="copiedTable"
                :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
                @new-connection="editingConn = null; connDialogOpen = true"
                @edit-connection="editingConn = $event; connDialogOpen = true"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport($event.connectionId, $event.database)"
                @new-query="createNewQuery($event)"
                @open-table="openTableTab"
                @open-table-details="openTableDetailsTab"
                @copy-table="handleCopyTable"
                @paste-table="openPasteTable"
                @refresh="refresh"
              />
              <QueriesSidebar
                v-else-if="panelId === 'queries'"
                :queries="savedQueries"
                :connections="connections"
                :active-query-id="activeTab?.savedQueryId ?? null"
                @open-query="openSavedQueryTab"
                @new-query="createNewQuery"
                @delete-query="deleteSavedQuery"
              />
              <NotebooksSidebar
                v-else-if="panelId === 'notebooks'"
                ref="notebooksRef"
                :connections="connections"
                :active-page-id="activeTab?.notebookPageId ?? null"
                @open-page="openNotebookPageTab"
                @page-deleted="closeNotebookPageTab"
              />
              <SqlFilesSidebar
                v-else-if="panelId === 'sql-files'"
                ref="sqlFilesRef"
                @open-file="openSqlFileTab"
              />
              <ActiveConnectionsPanel
                v-else-if="panelId === 'active-connections'"
                ref="activeConnectionsRef"
              />
              <SnapshotsSidebar
                v-else-if="panelId === 'snapshots'"
                ref="snapshotsRef"
                @open-snapshot="openSnapshotTab($event)"
              />
            </template>
          </DockPanelHost>

          <!-- CENTER CONTENT AREA (Tabs + Active View + Inner-Bottom) -->
          <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden dbn-canvas">
            <div class="flex-1 flex flex-col min-w-0 min-h-0 p-1 overflow-hidden">
              <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden dbn-panel-card border dbn-border dbn-panel">
            <!-- Tab Bar INSIDE Center Content Area -->
            <div
              v-if="tabs.length > 0"
              class="h-9 border-b dbn-border dbn-panel px-2 flex items-center gap-1 overflow-x-auto overflow-y-hidden flex-shrink-0"
            >
              <div
                v-for="tab in tabs"
                :key="tab.id"
                :ref="(el) => setTabElRef(tab.id, el)"
                role="button"
                class="flex items-center gap-1.5 px-2.5 py-1 rounded text-xs flex-shrink-0 border transition-colors"
                :class="
                  activeTab?.id === tab.id
                    ? 'dbn-elevated dbn-accent-active font-medium'
                    : 'border-transparent dbn-muted hover:opacity-90'
                "
                @click="activeTabId = tab.id"
              >
                <AppIcon v-if="tab.kind === 'table'" name="table" size-class="w-3.5 h-3.5 text-emerald-400" />
                <AppIcon v-else-if="tab.kind === 'notebook-page'" name="notebook" size-class="w-3.5 h-3.5 text-indigo-400" />
                <AppIcon v-else name="query" size-class="w-3.5 h-3.5 text-cyan-400" />
                <span>{{ tab.title }}</span>
                <button type="button" class="hover:text-rose-400 ml-1" @click.stop="closeTab(tab.id)">
                  <X class="w-3 h-3" />
                </button>
              </div>
            </div>

            <!-- Active Tab Surface -->
            <main class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
              <div
                v-if="!activeTab"
                class="flex-1 flex flex-col items-center justify-center gap-2 text-xs dbn-muted p-6 text-center"
              >
                <AppIcon name="notebook" size-class="w-10 h-10 opacity-40" />
                <div class="font-medium">No open tab</div>
                <div>Open a Table, Query, Notebook Page, or SQL File from any docked panel.</div>
              </div>

              <TablePreviewTab
                v-else-if="activeTab.kind === 'table' && activeTab.tableName"
                :key="activeTab.id"
                :connection-id="activeTab.connectionId"
                :connection-name="connections.find((c) => c.id === activeTab?.connectionId)?.name"
                :environment="connections.find((c) => c.id === activeTab?.connectionId)?.environment"
                :database="activeTab.database"
                :table-name="activeTab.tableName"
                :initial-tab="activeTab.tableDetailSubTab ?? 'data'"
                class="flex-1 min-h-0"
              />

              <TableDetailsTab
                v-else-if="activeTab.kind === 'table-details' && activeTab.tableName"
                :key="activeTab.id"
                :connection-id="activeTab.connectionId"
                :database="activeTab.database"
                :table-name="activeTab.tableName"
                :initial-sub-tab="activeTab.tableDetailSubTab"
                class="flex-1 min-h-0"
                @open-data="
                  openTableTab({
                    connectionId: activeTab.connectionId,
                    database: activeTab.database,
                    tableName: activeTab.tableName!,
                  })
                "
                @altered="refresh()"
              />

              <NotebookPageView
                v-else-if="activeTab.kind === 'notebook-page' && activeTab.notebookPageId"
                :key="activeTab.id"
                :page-id="activeTab.notebookPageId"
                :diary-mode="activeTab.diaryMode"
                :connections="connections"
                class="flex-1 min-h-0"
                @title-updated="updateNotebookPageTabTitle"
                @export-to-table="openExportRowsToTable"
              />

              <SnapshotAnalyticsTab
                v-else-if="activeTab.kind === 'snapshot' && activeTab.snapshotId"
                :key="activeTab.id"
                :snapshot-id="activeTab.snapshotId"
                :initial-sub-tab="activeTab.snapshotSubTab"
                class="flex-1 min-h-0"
              />

              <div v-else class="flex-1 min-h-0 flex flex-col">
                <!-- Unified Query Toolbar -->
                <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-panel text-xs flex-shrink-0">
                  <div class="flex items-center gap-2 flex-wrap">
                    <input
                      v-if="activeTab.savedQueryId"
                      v-model="activeTab.title"
                      class="rounded-md border dbn-input px-2 py-1 text-xs font-medium w-36 focus:outline-none"
                      placeholder="Query title..."
                      @blur="persistActiveSavedQuery(activeTab)"
                    />
                    <div class="flex items-center gap-1.5">
                      <AppIcon name="server" size-class="w-3.5 h-3.5 text-sky-400" />
                      <div class="w-40">
                        <AppSelect
                          :model-value="activeTab.connectionId"
                          :options="connectionOptions"
                          placeholder="Select server..."
                          @update:model-value="onSelectQueryServer(String($event))"
                        />
                      </div>
                    </div>
                    <div class="flex items-center gap-1.5">
                      <AppIcon name="database" size-class="w-3.5 h-3.5 text-violet-400" />
                      <div class="w-40">
                        <AppSelect
                          :model-value="activeTab.database ?? ''"
                          :options="activeDatabaseOptions"
                          placeholder="Select database..."
                          @update:model-value="activeTab.database = String($event) || undefined"
                        />
                      </div>
                    </div>
                    <button
                      v-if="(activeTab.connectionId || activeConnectionId) && activeConnection?.driver !== 'redis'"
                      type="button"
                      class="inline-flex items-center gap-1 px-2 py-1 rounded border dbn-border dbn-elevated text-[11px] dbn-muted hover:opacity-100"
                      title="Refresh cached databases, tables &amp; columns"
                      @click="queryEditorRef?.refreshSchema()"
                    >
                      <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': queryEditorRef?.refreshingSchema }" />
                      <span>{{ (queryEditorRef?.cachedTableCount ?? 0) > 0 ? `${queryEditorRef?.cachedTableCount} tables` : "Schema" }}</span>
                    </button>
                    <span
                      v-if="activeConnection?.environment === 'prod'"
                      class="inline-flex items-center gap-1 px-2 py-0.5 rounded border dbn-badge-prod font-semibold text-[10px] uppercase tracking-wider"
                      title="Connected to PRODUCTION server — write/destructive queries require confirmation"
                    >
                      <AppIcon name="shield" size-class="w-3 h-3 text-rose-400" /> PRODUCTION
                    </span>
                  </div>

                  <div class="flex items-center gap-1 flex-wrap">
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Find &amp; Replace (Ctrl+F)"
                      @click="queryEditorRef?.openFind()"
                    >
                      <Search class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Toggle Comment (Ctrl+/)"
                      @click="queryEditorRef?.toggleComment()"
                    >
                      <MessageSquareCode class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Duplicate Line (Ctrl+D)"
                      @click="queryEditorRef?.duplicateLine()"
                    >
                      <Copy class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Expand Smart Selection (Alt+Up)"
                      @click="queryEditorRef?.expandSelection()"
                    >
                      <Expand class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Select Statement (Ctrl+Shift+L)"
                      @click="queryEditorRef?.selectStatement()"
                    >
                      <WrapText class="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      class="p-1.5 rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
                      title="Format SQL (Shift+Alt+F)"
                      @click="queryEditorRef?.format()"
                    >
                      <Sparkles class="w-3.5 h-3.5" />
                    </button>

                    <div class="w-px h-4 bg-white/10 mx-1" />

                    <button
                      type="button"
                      class="px-2 py-1 rounded-md border dbn-border text-[11px]"
                      :class="activeTx?.inTransaction ? 'border-amber-500/60 text-amber-400 bg-amber-950/30' : ''"
                      @click="toggleManualTx"
                    >
                      Tx: {{ activeTx?.inTransaction ? `Manual (${activeTx.pendingStatements})` : "Auto" }}
                    </button>
                    <template v-if="activeTx?.inTransaction">
                      <button
                        type="button"
                        class="px-2 py-1 rounded-md bg-emerald-600 hover:bg-emerald-500 text-white inline-flex items-center gap-1"
                        @click="commitManualTx"
                      >
                        <Check class="w-3 h-3" /> Commit
                      </button>
                      <button
                        type="button"
                        class="px-2 py-1 rounded-md border dbn-border inline-flex items-center gap-1"
                        @click="rollbackManualTx"
                      >
                        <RotateCcw class="w-3 h-3" /> Rollback
                      </button>
                    </template>
                    <button
                      type="button"
                      class="px-2.5 py-1 rounded-md border dbn-border inline-flex items-center gap-1"
                      title="Save"
                      @click="saveCurrentSqlFile"
                    >
                      <AppIcon name="save" size-class="w-3.5 h-3.5" /> Save
                    </button>
                    <button
                      v-if="activeTab.running"
                      type="button"
                      class="px-3 py-1 rounded-md bg-rose-600 hover:bg-rose-500 text-white font-medium inline-flex items-center gap-1"
                      @click="cancelQueryTab()"
                    >
                      <Square class="w-3 h-3 fill-current" /> Cancel
                    </button>
                    <button
                      v-else
                      type="button"
                      class="px-3 py-1 rounded-md dbn-accent-btn font-medium inline-flex items-center gap-1"
                      @click="runQueryTab()"
                    >
                      <AppIcon name="play" size-class="w-3.5 h-3.5" /> Run
                    </button>
                  </div>
                </div>

                <div class="flex-1 overflow-auto flex flex-col">
                  <SqlCodeEditor
                    ref="queryEditorRef"
                    :key="activeTab.id"
                    :model-value="activeTab.sql ?? ''"
                    :connection-id="activeTab.connectionId || activeConnectionId"
                    :database="activeTab.database"
                    :driver="activeConnection?.driver ?? 'sqlite'"
                    :show-toolbar="false"
                    flush
                    min-height="200px"
                    @update:model-value="activeTab.sql = $event"
                    @run="runQueryTab($event)"
                    @blur="persistActiveSavedQuery(activeTab)"
                  />

                  <div v-if="activeTab.error || activeTab.result" class="p-3 space-y-3">
                    <div v-if="activeTab.error" class="rounded-md border dbn-alert-error px-3 py-2 text-xs">
                      {{ activeTab.error }}
                    </div>

                  <div v-if="activeTab.result" class="border dbn-border rounded-md overflow-hidden dbn-panel flex flex-col">
                    <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-elevated text-[11px]">
                      <div class="flex items-center gap-2">
                        <span class="dbn-muted">
                          {{ filteredResultRows.length.toLocaleString() }} / {{ activeTab.result.rowCount.toLocaleString() }} rows · {{ activeTab.result.executionTimeMs }} ms
                        </span>
                        <div v-if="activeTab.result.columns.length > 0" class="relative w-48">
                          <Search class="w-3 h-3 dbn-muted absolute left-2 top-1.5" />
                          <input
                            v-model="resultFilter"
                            class="w-full rounded border dbn-input pl-6 pr-2 py-0.5 text-[11px]"
                            placeholder="Filter result rows..."
                          />
                        </div>
                      </div>
                      <div v-if="activeTab.result.columns.length > 0" class="flex items-center gap-1.5">
                        <button
                          type="button"
                          class="px-2 py-0.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1 hover:opacity-90"
                          @click="exportQueryResult('csv')"
                        >
                          <Download class="w-3 h-3" /> CSV
                        </button>
                        <button
                          type="button"
                          class="px-2 py-0.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1 hover:opacity-90"
                          @click="exportQueryResult('json')"
                        >
                          <Download class="w-3 h-3" /> JSON
                        </button>
                        <button
                          type="button"
                          class="px-2 py-0.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1 hover:opacity-90"
                          @click="
                            openExportRowsToTable({
                              columns: activeTab.result.columns,
                              rows: filteredResultRows,
                              connectionId: activeTab.connectionId || activeConnectionId,
                              database: activeTab.database,
                            })
                          "
                        >
                          <AppIcon name="database" size-class="w-3 h-3 text-sky-400" /> Export to Table
                        </button>
                      </div>
                    </div>
                    <div class="overflow-auto">
                    <table v-if="activeTab.result.columns.length > 0" class="w-full text-xs border-collapse">
                      <thead class="sticky top-0 dbn-elevated border-b dbn-border">
                        <tr>
                          <th
                            v-for="(col, cIdx) in activeTab.result.columns"
                            :key="col"
                            class="px-3 py-1.5 text-left font-medium border-r dbn-border cursor-pointer hover:opacity-80"
                            @click="toggleResultSort(cIdx)"
                          >
                            <span class="inline-flex items-center gap-1">
                              <span>{{ col }}</span>
                              <ArrowUp v-if="resultSortCol === cIdx && resultSortDir === 'asc'" class="w-3 h-3" />
                              <ArrowDown v-else-if="resultSortCol === cIdx && resultSortDir === 'desc'" class="w-3 h-3" />
                            </span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="(row, idx) in filteredResultRows" :key="idx" class="border-b dbn-border">
                          <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-3 py-1 font-mono border-r dbn-border">
                            {{ cell === null || cell === undefined ? "NULL" : cell }}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                    <div v-else class="p-3 text-xs dbn-muted">
                      {{ activeTab.result.message || "Query executed successfully." }}
                    </div>
                    </div>
                  </div>
                  </div>
                </div>
              </div>
            </main>
              </div>
            </div>

            <!-- Zone: INNER-BOTTOM -->
            <DockPanelHost
              zone="inner-bottom"
              orientation="horizontal"
              :panels="panelsInZone('inner-bottom')"
              :size="zoneSizes['inner-bottom']"
              :dragging-panel-id="draggingPanelId"
              @start-drag="startDrag"
              @end-drag="endDrag"
              @drop-zone="movePanelToZone(draggingPanelId!, $event)"
              @close-panel="togglePanel"
              @resize="setZoneSize('inner-bottom', $event)"
            >
              <template #actions="{ panelId }">
                <PanelHeaderActions
                  :panel-id="panelId"
                  @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                  @new-group="explorerRef?.toggleNewGroup()"
                  @new-connection="editingConn = null; connDialogOpen = true"
                  @new-query="createNewQuery"
                  @new-notebook="notebooksRef?.toggleCreateNotebook()"
                  @attach-folder="sqlFilesRef?.attachFolder()"
                  @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
                  @new-sql-file="sqlFilesRef?.toggleCreate('file')"
                  @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
                />
              </template>
              <template #default="{ panelId }">
                <DatabaseExplorerSidebar
                  v-if="panelId === 'explorer'"
                  ref="explorerRef"
                  :groups="groups"
                  :connections="connections"
                  :active-connection-id="activeConnectionId"
                  :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
                  @new-connection="editingConn = null; connDialogOpen = true"
                  @edit-connection="editingConn = $event; connDialogOpen = true"
                  @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                  @open-table="openTableTab"
                  @open-table-details="openTableDetailsTab"
                  @new-query="createNewQuery($event)"
                  :copied-table="copiedTable"
                  @copy-table="handleCopyTable"
                  @paste-table="openPasteTable"
                  @refresh="refresh"
                />
                <QueriesSidebar
                  v-else-if="panelId === 'queries'"
                  :queries="savedQueries"
                  :connections="connections"
                  :active-query-id="activeTab?.savedQueryId ?? null"
                  @open-query="openSavedQueryTab"
                  @new-query="createNewQuery"
                  @delete-query="deleteSavedQuery"
                />
                <NotebooksSidebar
                  v-else-if="panelId === 'notebooks'"
                  :connections="connections"
                  :active-page-id="activeTab?.notebookPageId ?? null"
                  @open-page="openNotebookPageTab"
                  @page-deleted="closeNotebookPageTab"
                />
                <SqlFilesSidebar
                  v-else-if="panelId === 'sql-files'"
                  ref="sqlFilesRef"
                  @open-file="openSqlFileTab"
                />
              </template>
            </DockPanelHost>
          </div>

          <!-- Zone: INNER-RIGHT -->
          <DockPanelHost
            zone="inner-right"
            :panels="panelsInZone('inner-right')"
            :size="zoneSizes['inner-right']"
            :dragging-panel-id="draggingPanelId"
            @start-drag="startDrag"
            @end-drag="endDrag"
            @drop-zone="movePanelToZone(draggingPanelId!, $event)"
            @close-panel="togglePanel"
            @resize="setZoneSize('inner-right', $event)"
          >
            <template #actions="{ panelId }">
              <PanelHeaderActions
                :panel-id="panelId"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                @new-group="explorerRef?.toggleNewGroup()"
                @new-connection="editingConn = null; connDialogOpen = true"
                @new-query="createNewQuery"
                @new-notebook="notebooksRef?.toggleCreateNotebook()"
                @attach-folder="sqlFilesRef?.attachFolder()"
                @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
                @new-sql-file="sqlFilesRef?.toggleCreate('file')"
                @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
              />
            </template>
            <template #default="{ panelId }">
              <DatabaseExplorerSidebar
                v-if="panelId === 'explorer'"
                ref="explorerRef"
                :groups="groups"
                :connections="connections"
                :active-connection-id="activeConnectionId"
                :copied-table="copiedTable"
                :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
                @new-connection="editingConn = null; connDialogOpen = true"
                @edit-connection="editingConn = $event; connDialogOpen = true"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport($event.connectionId, $event.database)"
                @new-query="createNewQuery($event)"
                @open-table="openTableTab"
                @open-table-details="openTableDetailsTab"
                @copy-table="handleCopyTable"
                @paste-table="openPasteTable"
                @refresh="refresh"
              />
              <QueriesSidebar
                v-else-if="panelId === 'queries'"
                :queries="savedQueries"
                :connections="connections"
                :active-query-id="activeTab?.savedQueryId ?? null"
                @open-query="openSavedQueryTab"
                @new-query="createNewQuery"
                @delete-query="deleteSavedQuery"
              />
              <NotebooksSidebar
                v-else-if="panelId === 'notebooks'"
                ref="notebooksRef"
                :connections="connections"
                :active-page-id="activeTab?.notebookPageId ?? null"
                @open-page="openNotebookPageTab"
                @page-deleted="closeNotebookPageTab"
              />
              <SqlFilesSidebar
                v-else-if="panelId === 'sql-files'"
                ref="sqlFilesRef"
                @open-file="openSqlFileTab"
              />
              <ActiveConnectionsPanel
                v-else-if="panelId === 'active-connections'"
                ref="activeConnectionsRef"
              />
              <SnapshotsSidebar
                v-else-if="panelId === 'snapshots'"
                ref="snapshotsRef"
                @open-snapshot="openSnapshotTab($event)"
              />
            </template>
          </DockPanelHost>

          <!-- Zone: RIGHT -->
          <DockPanelHost
            zone="right"
            :panels="panelsInZone('right')"
            :size="zoneSizes.right"
            :dragging-panel-id="draggingPanelId"
            @start-drag="startDrag"
            @end-drag="endDrag"
            @drop-zone="movePanelToZone(draggingPanelId!, $event)"
            @close-panel="togglePanel"
            @resize="setZoneSize('right', $event)"
          >
            <template #actions="{ panelId }">
              <PanelHeaderActions
                :panel-id="panelId"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
                @new-group="explorerRef?.toggleNewGroup()"
                @new-connection="editingConn = null; connDialogOpen = true"
                @new-query="createNewQuery"
                @new-notebook="notebooksRef?.toggleCreateNotebook()"
                @attach-folder="sqlFilesRef?.attachFolder()"
                @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
                @new-sql-file="sqlFilesRef?.toggleCreate('file')"
                @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
              />
            </template>
            <template #default="{ panelId }">
              <DatabaseExplorerSidebar
                v-if="panelId === 'explorer'"
                ref="explorerRef"
                :groups="groups"
                :connections="connections"
                :active-connection-id="activeConnectionId"
                :copied-table="copiedTable"
                :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
                @new-connection="editingConn = null; connDialogOpen = true"
                @edit-connection="editingConn = $event; connDialogOpen = true"
                @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport($event.connectionId, $event.database)"
                @new-query="createNewQuery($event)"
                @open-table="openTableTab"
                @open-table-details="openTableDetailsTab"
                @copy-table="handleCopyTable"
                @paste-table="openPasteTable"
                @refresh="refresh"
              />
              <QueriesSidebar
                v-else-if="panelId === 'queries'"
                :queries="savedQueries"
                :connections="connections"
                :active-query-id="activeTab?.savedQueryId ?? null"
                @open-query="openSavedQueryTab"
                @new-query="createNewQuery"
                @delete-query="deleteSavedQuery"
              />
              <NotebooksSidebar
                v-else-if="panelId === 'notebooks'"
                ref="notebooksRef"
                :connections="connections"
                :active-page-id="activeTab?.notebookPageId ?? null"
                @open-page="openNotebookPageTab"
                @page-deleted="closeNotebookPageTab"
              />
              <SqlFilesSidebar
                v-else-if="panelId === 'sql-files'"
                ref="sqlFilesRef"
                @open-file="openSqlFileTab"
              />
              <ActiveConnectionsPanel
                v-else-if="panelId === 'active-connections'"
                ref="activeConnectionsRef"
              />
              <SnapshotsSidebar
                v-else-if="panelId === 'snapshots'"
                ref="snapshotsRef"
                @open-snapshot="openSnapshotTab($event)"
              />
            </template>
          </DockPanelHost>
        </div>

        <!-- Zone: BOTTOM -->
        <DockPanelHost
          zone="bottom"
          orientation="horizontal"
          :panels="panelsInZone('bottom')"
          :size="zoneSizes.bottom"
          :dragging-panel-id="draggingPanelId"
          @start-drag="startDrag"
          @end-drag="endDrag"
          @drop-zone="movePanelToZone(draggingPanelId!, $event)"
          @close-panel="togglePanel"
          @resize="setZoneSize('bottom', $event)"
        >
          <template #actions="{ panelId }">
            <PanelHeaderActions
              :panel-id="panelId"
              @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
              @new-group="explorerRef?.toggleNewGroup()"
              @new-connection="editingConn = null; connDialogOpen = true"
              @new-query="createNewQuery"
              @new-notebook="notebooksRef?.toggleCreateNotebook()"
              @attach-folder="sqlFilesRef?.attachFolder()"
              @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
              @new-sql-file="sqlFilesRef?.toggleCreate('file')"
              @refresh-sql-files="sqlFilesRef?.refresh()"
                @refresh-active-connections="activeConnectionsRef?.refresh()"
                @refresh-snapshots="snapshotsRef?.refresh()"
            />
          </template>
          <template #default="{ panelId }">
            <DatabaseExplorerSidebar
              v-if="panelId === 'explorer'"
              ref="explorerRef"
              :groups="groups"
              :connections="connections"
              :active-connection-id="activeConnectionId"
              :active-table="activeExplorerTable"
              @expanded-change="handleExplorerExpandedChange"
              @select-connection="activeConnectionId = $event"
              @new-connection="editingConn = null; connDialogOpen = true"
              @edit-connection="editingConn = $event; connDialogOpen = true"
              @open-drivers="driversDialogOpen = true"
                @import-excel="openExcelImport()"
              @open-table="openTableTab"
              @open-table-details="openTableDetailsTab"
              @new-query="createNewQuery($event)"
              :copied-table="copiedTable"
              @copy-table="handleCopyTable"
              @paste-table="openPasteTable"
              @refresh="refresh"
            />
            <QueriesSidebar
              v-else-if="panelId === 'queries'"
              :queries="savedQueries"
              :connections="connections"
              :active-query-id="activeTab?.savedQueryId ?? null"
              @open-query="openSavedQueryTab"
              @new-query="createNewQuery"
              @delete-query="deleteSavedQuery"
            />
            <NotebooksSidebar
              v-else-if="panelId === 'notebooks'"
              :connections="connections"
              :active-page-id="activeTab?.notebookPageId ?? null"
              @open-page="openNotebookPageTab"
              @page-deleted="closeNotebookPageTab"
            />
            <SqlFilesSidebar
              v-else-if="panelId === 'sql-files'"
              ref="sqlFilesRef"
              @open-file="openSqlFileTab"
            />
          </template>
        </DockPanelHost>
      </div>
    </div>

    <!-- Bottom Status Bar -->
    <footer class="h-8 border-t dbn-border dbn-rail px-3 py-1 flex items-center justify-between text-[11px] dbn-muted flex-shrink-0 gap-2">
      <div class="flex items-center gap-3 min-w-0">
        <span v-if="activeConnection" class="flex items-center gap-1.5 flex-shrink-0">
          <span class="w-2 h-2 rounded-full bg-emerald-400" />
          <span class="font-medium">{{ activeConnection.name }}</span>
          <span>({{ activeConnection.driver }})</span>
        </span>
        <span v-else class="flex-shrink-0">No active connection</span>
        <span v-if="activeTx?.inTransaction" class="text-amber-400 flex-shrink-0">
          Manual Tx ({{ activeTx.pendingStatements }} pending)
        </span>
        <span
          v-if="copiedTableWithName"
          class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-sky-500/15 text-sky-400 border border-sky-500/30 truncate max-w-[360px]"
          title="Copied table ready to paste (Ctrl+V or right-click target database)"
        >
          <ClipboardCopy class="w-3 h-3 flex-shrink-0" />
          <span class="truncate">
            Copied: {{ copiedTableWithName.connectionName || copiedTableWithName.connectionId }} /
            {{ copiedTableWithName.database ? `${copiedTableWithName.database}.` : "" }}{{ copiedTableWithName.tableName }}
          </span>
          <button type="button" class="hover:opacity-80 flex-shrink-0" title="Clear copied table" @click="copiedTable = null">
            <X class="w-3 h-3" />
          </button>
        </span>
      </div>
      <div class="flex items-center gap-2 flex-shrink-0">
        <button
          type="button"
          class="px-2 py-0.5 rounded hover:bg-white/5 inline-flex items-center gap-1 transition-colors"
          :class="runningJobsCount > 0 ? 'text-sky-400 font-medium' : ''"
          title="Toggle Floating Progress Panel"
          @click="floatingProgressOpen = !floatingProgressOpen"
        >
          <Loader2 v-if="runningJobsCount > 0" class="w-3 h-3 animate-spin" />
          <Activity v-else class="w-3 h-3" />
          <span>Progress{{ runningJobsCount > 0 ? ` (${runningJobsCount})` : "" }}</span>
        </button>
        <button
          type="button"
          class="font-mono pl-1 hover:opacity-100 inline-flex items-center gap-1.5"
          title="Check for Updates &amp; App Info"
          @click="updateDialogOpen = true"
        >
          <span>DBNote v{{ systemInfo?.version || "0.2.0-beta.1" }}</span>
          <span
            v-if="availableUpdate?.updateAvailable"
            class="px-1.5 py-0.5 rounded-full bg-sky-500/20 text-sky-400 text-[10px] font-sans font-medium"
          >
            Update v{{ availableUpdate.latestVersion }}
          </span>
        </button>
      </div>
    </footer>

    <ConnectionDialog
      v-model:open="connDialogOpen"
      :groups="groups"
      :editing="editingConn"
      @group-created="refresh()"
      @saved="
        (conn) => {
          activeConnectionId = conn.id;
          refresh();
        }
      "
    />
    <DriverManagerDialog v-model:open="driversDialogOpen" />
    <ExcelImportDialog
      :open="excelImportOpen"
      :connections="connections"
      :initial-connection-id="excelImportConnId"
      :initial-database="excelImportDb"
      @close="excelImportOpen = false"
      @imported="refresh()"
      @open-table="openTableTab($event)"
    />
    <TableTransferDialog
      :open="transferOpen"
      :connections="connections"
      :source="transferSource"
      :initial-target-connection-id="transferTargetConnId"
      :initial-target-database="transferTargetDb"
      @close="transferOpen = false"
      @transferred="
        () => {
          transferOpen = false;
          floatingProgressOpen = true;
          floatingProgressRef?.refresh();
          refresh();
        }
      "
      @open-table="openTableTab($event)"
    />
    <AppearanceDialog v-model:open="appearanceDialogOpen" />
    <UpdateDialog
      :open="updateDialogOpen"
      :system-info="systemInfo"
      @close="updateDialogOpen = false"
      @update-found="availableUpdate = $event"
    />
    <ProdConfirmDialog
      :open="prodConfirm.open"
      :connection-name="prodConfirm.connectionName"
      :database="prodConfirm.database"
      :sql="prodConfirm.sql"
      :risk="prodConfirm.risk"
      @cancel="prodConfirm.open = false"
      @confirm="
        (allowDestr) => {
          const sql = prodConfirm.sql;
          prodConfirm.open = false;
          void runQueryTab(sql, allowDestr, true);
        }
      "
    />
    <QuickSearchModal
      :open="quickSearchOpen"
      :mode="quickSearchMode"
      :connections="connections"
      :queries="savedQueries"
      :active-connection-id="activeConnectionId"
      @close="quickSearchOpen = false"
      @update:mode="quickSearchMode = $event"
      @open-table="openTableTab($event)"
      @open-query="openSavedQueryTab($event)"
      @open-page="openNotebookPageTab($event)"
      @open-file="openSqlFileTab($event)"
    />
    <FloatingProgressPanel
      ref="floatingProgressRef"
      :open="floatingProgressOpen"
      @close="floatingProgressOpen = false"
      @open-tools="draftJobFromProgress = null; toolsPopupOpen = true"
      @create-task="
        (job: BackgroundJob) => {
          if (job.taskKind && job.taskConfig) {
            draftJobFromProgress = { kind: job.taskKind, title: job.title, config: job.taskConfig };
            toolsPopupOpen = true;
          }
        }
      "
      @update:running-count="runningJobsCount = $event"
      @auto-open="floatingProgressOpen = true"
    />
    <ToolsPopupPanel
      :open="toolsPopupOpen"
      :connections="connections"
      :initial-connection-id="activeConnectionId"
      :draft-job="draftJobFromProgress"
      @close="toolsPopupOpen = false; draftJobFromProgress = null"
      @job-started="
        () => {
          toolsPopupOpen = false;
          draftJobFromProgress = null;
          floatingProgressOpen = true;
          floatingProgressRef?.refresh();
        }
      "
      @open-import-dialog="
        () => {
          toolsPopupOpen = false;
          openExcelImport();
        }
      "
    />
  </div>
</template>
