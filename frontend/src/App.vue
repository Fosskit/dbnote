<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { Activity, ClipboardCopy, Copy, Keyboard, Loader2, Minus, Plus, Square, Wrench, X } from "lucide-vue-next";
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
import AppTooltip from "./components/ui/AppTooltip.vue";
import AppConfirmDialog from "./components/ui/AppConfirmDialog.vue";
import AppContextMenu, { type ContextMenuItem } from "./components/ui/AppContextMenu.vue";
import type { SelectOption } from "./components/ui/AppSelect.vue";
import QuickSearchModal, { type QuickSearchMode } from "./components/ui/QuickSearchModal.vue";
import DockPanelContent from "./components/layout/DockPanelContent.vue";
import ConnectionDialog from "./features/connections/ConnectionDialog.vue";
import DriverManagerDialog from "./features/connections/DriverManagerDialog.vue";
import FloatingProgressPanel from "./features/connections/FloatingProgressPanel.vue";
import ProdConfirmDialog from "./features/connections/ProdConfirmDialog.vue";
import type { TransferSourceSpec } from "./features/explorer/TableTransferDialog.vue";
import TablePreviewTab from "./features/explorer/TablePreviewTab.vue";
import TableDetailsTab from "./features/explorer/TableDetailsTab.vue";
import QueryTabView from "./features/query/QueryTabView.vue";
import NotebookPageView from "./features/notebook/NotebookPageView.vue";
import { useTheme } from "./composables/useTheme";
import { isConnected } from "./composables/useConnectionState";
import { useWorkspaceLayout, type DockZone, type PanelId } from "./composables/useWorkspaceLayout";
import { useSchemaCache } from "./features/editor/useSchemaCache";
import { classifySqlRiskClient } from "./features/editor/sqlStatements";

const ToolsPopupPanel = defineAsyncComponent(() => import("./features/tools/ToolsPopupPanel.vue"));
const ExcelImportDialog = defineAsyncComponent(() => import("./features/explorer/ExcelImportDialog.vue"));
const TableTransferDialog = defineAsyncComponent(() => import("./features/explorer/TableTransferDialog.vue"));
const SnapshotAnalyticsTab = defineAsyncComponent(() => import("./features/notebook/SnapshotAnalyticsTab.vue"));
const AppearanceDialog = defineAsyncComponent(() => import("./features/settings/AppearanceDialog.vue"));
const UpdateDialog = defineAsyncComponent(() => import("./features/settings/UpdateDialog.vue"));
const ShortcutsModal = defineAsyncComponent(() => import("./components/ui/ShortcutsModal.vue"));

const {
  panels,
  zoneSizes,
  draggingPanelId,
  panelsInZone,
  isPanelVisible,
  togglePanel,
  toggleZone,
  movePanelToZone,
  movePanelToNextZone,
  effectiveZoneSize,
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

const explorerRef = ref<{ hydrateExpanded?: (conns: string[], dbs: string[]) => Promise<void> | void } | null>(null);
const sqlFilesRef = ref<{ refresh?: () => Promise<void> | void } | null>(null);
const activeConnectionsRef = ref<{ refresh?: () => Promise<void> | void } | null>(null);
const { ensureSchema: ensureCachedSchema } = useSchemaCache();

function registerSidebarRef(kind: "explorer" | "notebooks" | "sql-files" | "active-connections" | "snapshots", el: unknown) {
  if (!el) return;
  if (kind === "explorer") explorerRef.value = el as { hydrateExpanded?: (conns: string[], dbs: string[]) => Promise<void> | void };
  if (kind === "sql-files") sqlFilesRef.value = el as { refresh?: () => Promise<void> | void };
  if (kind === "active-connections") activeConnectionsRef.value = el as { refresh?: () => Promise<void> | void };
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

let tabsStorageTimer: ReturnType<typeof setTimeout> | null = null;

function persistTabsToLocalStorage() {
  try {
    localStorage.setItem(OPEN_TABS_KEY, JSON.stringify(serializeTabsForWorkspace()));
  } catch {
    // ignore storage quota errors
  }
}

watch(
  tabs,
  () => {
    if (tabsStorageTimer) clearTimeout(tabsStorageTimer);
    tabsStorageTimer = setTimeout(() => {
      tabsStorageTimer = null;
      persistTabsToLocalStorage();
    }, 500);
  },
  { deep: true },
);

const tabStripRef = ref<HTMLElement | null>(null);
const tabElRefs = new Map<string, HTMLElement>();

function handleTabStripWheel(ev: WheelEvent) {
  const el = tabStripRef.value;
  if (!el) return;
  const delta = Math.abs(ev.deltaY) >= Math.abs(ev.deltaX) ? ev.deltaY : ev.deltaX;
  el.scrollLeft += delta;
}

function setTabElRef(id: string, el: unknown) {
  if (el instanceof HTMLElement) {
    tabElRefs.set(id, el);
  } else {
    tabElRefs.delete(id);
  }
}

watch(
  activeTabId,
  (id) => {
    if (id) localStorage.setItem(ACTIVE_TAB_KEY, id);
    else localStorage.removeItem(ACTIVE_TAB_KEY);
    if (!id) return;
    const strip = tabStripRef.value;
    const tabEl = tabElRefs.get(id);
    if (!strip || !tabEl) return;
    const sRect = strip.getBoundingClientRect();
    const tRect = tabEl.getBoundingClientRect();
    const reducedMotion = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const behavior: ScrollBehavior = reducedMotion ? "auto" : "smooth";
    if (tRect.left < sRect.left) {
      strip.scrollBy({ left: tRect.left - sRect.left, behavior });
    } else if (tRect.right > sRect.right) {
      strip.scrollBy({ left: tRect.right - sRect.right, behavior });
    }
  },
  { flush: "post" },
);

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

const shortcutsDialogOpen = ref(false);
const shortcutNotice = ref<string | null>(null);
let shortcutNoticeTimer: ReturnType<typeof setTimeout> | null = null;
const closedTabsHistory = ref<OpenTab[]>([]);

function showShortcutNotice(msg: string) {
  shortcutNotice.value = msg;
  if (shortcutNoticeTimer) clearTimeout(shortcutNoticeTimer);
  shortcutNoticeTimer = setTimeout(() => {
    shortcutNotice.value = null;
  }, 3500);
}

function reopenLastClosedTab() {
  const prev = closedTabsHistory.value.pop();
  if (!prev) return;
  const existing = tabs.value.find((t) => t.id === prev.id);
  if (existing) {
    activeTabId.value = existing.id;
    return;
  }
  tabs.value = [...tabs.value, prev];
  activeTabId.value = prev.id;
}

function cycleTab(delta: 1 | -1) {
  if (tabs.value.length <= 1) return;
  const idx = tabs.value.findIndex((t) => t.id === activeTab.value?.id);
  const current = idx >= 0 ? idx : 0;
  const nextIdx = (current + delta + tabs.value.length) % tabs.value.length;
  activeTabId.value = tabs.value[nextIdx].id;
}

function jumpToTabByNumber(num: number) {
  if (tabs.value.length === 0) return;
  const target = num === 9 ? tabs.value[tabs.value.length - 1] : tabs.value[num - 1];
  if (target) activeTabId.value = target.id;
}

function closeTabOrApp() {
  if (activeTab.value) {
    closeTab(activeTab.value.id);
    return;
  }
  if (hasDesktopControls.value) {
    if (activeTx.value?.inTransaction) {
      showShortcutNotice("Commit or rollback the active manual transaction before closing DBNote.");
      return;
    }
    flushWorkspaceSave();
    windowClose();
  }
}

function handleGlobalShortcut(ev: KeyboardEvent) {
  const mod = ev.ctrlKey || ev.metaKey;
  if (ev.key === "F1" && !mod && !ev.altKey && !ev.shiftKey) {
    ev.preventDefault();
    shortcutsDialogOpen.value = !shortcutsDialogOpen.value;
    return;
  }
  if (mod && ev.shiftKey && !ev.altKey && (ev.key === "?" || ev.key === "/")) {
    ev.preventDefault();
    shortcutsDialogOpen.value = !shortcutsDialogOpen.value;
    return;
  }

  // Suppress workspace shortcuts while a modal dialog is open
  if (typeof document !== "undefined" && document.querySelector('[role="dialog"]')) {
    return;
  }

  if (!mod) return;
  const key = ev.key.toLowerCase();

  if (ev.altKey && !ev.shiftKey && key === "n") {
    ev.preventDefault();
    void createNewQuery();
    return;
  }
  if (ev.altKey) return;

  if (ev.key === "Tab") {
    ev.preventDefault();
    cycleTab(ev.shiftKey ? -1 : 1);
    return;
  }
  if (!ev.shiftKey && (ev.key === "PageDown" || ev.key === "PageUp")) {
    ev.preventDefault();
    cycleTab(ev.key === "PageDown" ? 1 : -1);
    return;
  }

  if (ev.shiftKey && key === "f") {
    ev.preventDefault();
    openQuickSearch("content");
    return;
  }
  if (ev.shiftKey && key === "t") {
    ev.preventDefault();
    reopenLastClosedTab();
    return;
  }
  if (ev.shiftKey) return;

  if (key === "w") {
    ev.preventDefault();
    closeTabOrApp();
  } else if (key === "s") {
    ev.preventDefault();
    if (activeTab.value?.kind === "query") {
      void saveCurrentSqlFile();
    }
  } else if (key === "b") {
    ev.preventDefault();
    toggleZone("left");
  } else if (key === "j") {
    ev.preventDefault();
    toggleZone("bottom");
  } else if (/^[1-9]$/.test(key)) {
    if (tabs.value.length > 0) {
      ev.preventDefault();
      jumpToTabByNumber(Number(key));
    }
  } else if (key === "t") {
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

function handleBrowserShortcutGuard(ev: KeyboardEvent) {
  if (ev.defaultPrevented) return;
  const mod = ev.ctrlKey || ev.metaKey;
  const key = ev.key.toLowerCase();

  if (
    (!mod && !ev.altKey && (ev.key === "F5" || ev.key === "F12")) ||
    (mod && !ev.altKey && (key === "r" || key === "p" || key === "u")) ||
    (mod && ev.shiftKey && !ev.altKey && key === "i") ||
    (ev.altKey && !mod && (ev.key === "ArrowLeft" || ev.key === "ArrowRight"))
  ) {
    ev.preventDefault();
  }
}

function handleBrowserContextMenuGuard(ev: MouseEvent) {
  if (ev.defaultPrevented) return;
  const target = ev.target instanceof Element ? ev.target : null;
  if (target?.closest('input, textarea, [contenteditable="true"], [contenteditable=""], .cm-editor')) {
    return;
  }
  if (window.getSelection()?.toString().trim()) {
    return;
  }
  ev.preventDefault();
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
  const closing = idx >= 0 ? tabs.value[idx] : null;
  if (closing) {
    if (closing.running) {
      closing.abortController?.abort();
      if (closing.activeQueryId) {
        void api.cancelQuery(closing.activeQueryId).catch(() => undefined);
      }
    }
    const snapshot: OpenTab = {
      ...closing,
      result: null,
      error: null,
      running: false,
      abortController: undefined,
      activeQueryId: undefined,
    };
    closedTabsHistory.value = [...closedTabsHistory.value.slice(-19), snapshot];
  }
  tabs.value = tabs.value.filter((t) => t.id !== id);
  if (activeTabId.value === id) {
    activeTabId.value = tabs.value[Math.max(0, idx - 1)]?.id ?? null;
  }
}

const draggedTabId = ref<string | null>(null);
const tabDropTarget = ref<{ id: string; position: "before" | "after" } | null>(null);

function moveTab(fromId: string, toId: string, position: "before" | "after") {
  if (fromId === toId) return;
  const fromIdx = tabs.value.findIndex((t) => t.id === fromId);
  if (fromIdx < 0) return;
  const next = [...tabs.value];
  const [moved] = next.splice(fromIdx, 1);
  const toIdx = next.findIndex((t) => t.id === toId);
  if (toIdx < 0) return;
  next.splice(position === "after" ? toIdx + 1 : toIdx, 0, moved);
  tabs.value = next;
}

function onTabDragStart(e: DragEvent, tabId: string) {
  e.stopPropagation();
  draggedTabId.value = tabId;
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/x-dbnote-tab", tabId);
  }
}

function onTabDragOver(e: DragEvent, tabId: string) {
  if (!draggedTabId.value || draggedTabId.value === tabId) return;
  e.preventDefault();
  e.stopPropagation();
  if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
  tabDropTarget.value = {
    id: tabId,
    position: e.clientX < rect.left + rect.width / 2 ? "before" : "after",
  };
}

function onTabDrop(e: DragEvent, tabId: string) {
  e.preventDefault();
  e.stopPropagation();
  if (draggedTabId.value && tabDropTarget.value && draggedTabId.value !== tabId) {
    moveTab(draggedTabId.value, tabDropTarget.value.id, tabDropTarget.value.position);
  }
  draggedTabId.value = null;
  tabDropTarget.value = null;
}

function onTabDragEnd() {
  draggedTabId.value = null;
  tabDropTarget.value = null;
}

function onTabKeydown(e: KeyboardEvent, tabId: string) {
  if (!e.altKey || !e.shiftKey) return;
  const idx = tabs.value.findIndex((t) => t.id === tabId);
  if (idx < 0) return;
  if (e.key === "ArrowLeft" && idx > 0) {
    e.preventDefault();
    moveTab(tabId, tabs.value[idx - 1].id, "before");
  } else if (e.key === "ArrowRight" && idx < tabs.value.length - 1) {
    e.preventDefault();
    moveTab(tabId, tabs.value[idx + 1].id, "after");
  }
}

function closeOtherTabs(keepId: string) {
  for (const t of tabs.value.filter((item) => item.id !== keepId)) {
    closeTab(t.id);
  }
  activeTabId.value = keepId;
}

function closeTabsToLeft(id: string) {
  const idx = tabs.value.findIndex((t) => t.id === id);
  if (idx <= 0) return;
  for (const t of tabs.value.slice(0, idx)) {
    closeTab(t.id);
  }
}

function closeTabsToRight(id: string) {
  const idx = tabs.value.findIndex((t) => t.id === id);
  if (idx < 0) return;
  for (const t of tabs.value.slice(idx + 1)) {
    closeTab(t.id);
  }
}

function closeAllTabs() {
  for (const t of [...tabs.value]) {
    closeTab(t.id);
  }
}

function closeTableTabsForConnection(connectionId: string) {
  delete txStatusByConn[connectionId];
  for (const t of tabs.value.filter(
    (tab) => tab.connectionId === connectionId && (tab.kind === "table" || tab.kind === "table-details"),
  )) {
    closeTab(t.id);
  }
}

const tabMenu = reactive({ open: false, x: 0, y: 0, tabId: "", isStrip: false });

const tabMenuItems = computed<ContextMenuItem[]>(() => {
  if (tabMenu.isStrip) {
    return [
      { id: "new-query", label: "New Query", icon: "plus" },
      { id: "div-strip", label: "", divider: true },
      { id: "close-all", label: "Close All Tabs", icon: "trash", danger: true, disabled: tabs.value.length === 0 },
    ];
  }
  const idx = tabs.value.findIndex((t) => t.id === tabMenu.tabId);
  const hasOthers = tabs.value.length > 1;
  const hasLeft = idx > 0;
  const hasRight = idx >= 0 && idx < tabs.value.length - 1;
  return [
    { id: "close", label: "Close" },
    { id: "close-others", label: "Close Others", disabled: !hasOthers },
    { id: "close-left", label: "Close to the Left", disabled: !hasLeft },
    { id: "close-right", label: "Close to the Right", disabled: !hasRight },
    { id: "div-copy", label: "", divider: true },
    { id: "copy-title", label: "Copy Tab Title", icon: "copy" },
    { id: "div-all", label: "", divider: true },
    { id: "close-all", label: "Close All", icon: "trash", danger: true },
  ];
});

function openTabMenu(e: MouseEvent, tabId: string) {
  tabMenu.isStrip = false;
  tabMenu.tabId = tabId;
  tabMenu.x = e.clientX;
  tabMenu.y = e.clientY;
  tabMenu.open = true;
}

function openTabStripMenu(e: MouseEvent) {
  tabMenu.isStrip = true;
  tabMenu.tabId = "";
  tabMenu.x = e.clientX;
  tabMenu.y = e.clientY;
  tabMenu.open = true;
}

function handleTabMenuSelect(actionId: string) {
  if (actionId === "new-query") {
    createNewQuery();
    return;
  }
  if (actionId === "close-all") {
    closeAllTabs();
    return;
  }
  const id = tabMenu.tabId;
  if (!id) return;
  if (actionId === "close") closeTab(id);
  else if (actionId === "close-others") closeOtherTabs(id);
  else if (actionId === "close-left") closeTabsToLeft(id);
  else if (actionId === "close-right") closeTabsToRight(id);
  else if (actionId === "copy-title") {
    const t = tabs.value.find((item) => item.id === id);
    if (t) void navigator.clipboard?.writeText(t.title).catch(() => undefined);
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
  if (!isConnected(cid)) {
    const connName = connections.value.find((c) => c.id === cid)?.name || "Selected connection";
    tab.error = `"${connName}" is disconnected. Connect to it in the Connections panel before running queries.`;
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
  await sqlFilesRef.value?.refresh?.();
}

const railPanels: Array<{
  id: PanelId;
  icon: "database" | "query" | "notebook" | "sql-files" | "activity" | "camera";
  title: string;
  activeColor: string;
}> = [
  { id: "explorer", icon: "database", title: "Connections & Database Explorer", activeColor: "dbn-text-info" },
  { id: "queries", icon: "query", title: "Saved Queries", activeColor: "dbn-text-info" },
  { id: "notebooks", icon: "notebook", title: "Notebooks & Diary", activeColor: "dbn-text-indigo" },
  { id: "sql-files", icon: "sql-files", title: "File Explorer", activeColor: "dbn-text-warning" },
  { id: "snapshots", icon: "camera", title: "Snapshots & Data Analytics", activeColor: "dbn-text-danger" },
  { id: "active-connections", icon: "activity", title: "Active Sessions & Pool Guard", activeColor: "dbn-text-success" },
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
  if (tabsStorageTimer) {
    clearTimeout(tabsStorageTimer);
    tabsStorageTimer = null;
    persistTabsToLocalStorage();
  }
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
  if (!import.meta.env.DEV) {
    window.addEventListener("keydown", handleBrowserShortcutGuard);
    window.addEventListener("contextmenu", handleBrowserContextMenuGuard);
  }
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
      void explorerRef.value?.hydrateExpanded?.(explorerExpandedConns.value, explorerExpandedDbs.value);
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
  window.removeEventListener("pywebviewready", detectDesktopControls);
  window.removeEventListener("beforeunload", flushWorkspaceSave);
  window.removeEventListener("keydown", handleGlobalShortcut, true);
  if (!import.meta.env.DEV) {
    window.removeEventListener("keydown", handleBrowserShortcutGuard);
    window.removeEventListener("contextmenu", handleBrowserContextMenuGuard);
  }
});

const dockCommonProps = computed(() => ({
  draggingPanelId: draggingPanelId.value,
  groups: groups.value,
  connections: connections.value,
  savedQueries: savedQueries.value,
  activeConnectionId: activeConnectionId.value,
  copiedTable: copiedTable.value,
  activeExplorerTable: activeExplorerTable.value,
  activeQueryId: activeTab.value?.savedQueryId ?? null,
  activePageId: activeTab.value?.notebookPageId ?? null,
}));

const dockCommonListeners = {
  startDrag,
  endDrag,
  dropZone: (z: Parameters<typeof movePanelToZone>[1]) => movePanelToZone(draggingPanelId.value!, z),
  closePanel: togglePanel,
  cycleZone: movePanelToNextZone,
  moveToZone: ({ id, zone }: { id: PanelId; zone: DockZone }) => movePanelToZone(id, zone),
  registerRef: registerSidebarRef,
  openDrivers: () => { driversDialogOpen.value = true; },
  importExcel: (ev?: { connectionId?: string; database?: string }) => openExcelImport(ev?.connectionId, ev?.database),
  newConnection: () => { editingConn.value = null; connDialogOpen.value = true; },
  editConnection: (c: ConnectionConfig) => { editingConn.value = c; connDialogOpen.value = true; },
  duplicateConnection: (c: ConnectionConfig) => {
    editingConn.value = {
      ...c,
      id: crypto.randomUUID(),
      name: `${c.name} (Copy)`,
      password: "",
      hasPassword: false,
      ssh: c.ssh
        ? { ...c.ssh, password: "", passphrase: "", hasPassword: false, hasPassphrase: false }
        : c.ssh,
    };
    connDialogOpen.value = true;
  },
  openTools: (payload: { kind: TaskKind; title: string; config: Record<string, unknown> }) => {
    draftJobFromProgress.value = payload;
    toolsPopupOpen.value = true;
  },
  selectConnection: (id: string) => { activeConnectionId.value = id; },
  openSessions: () => {
    if (!isPanelVisible("active-connections")) {
      togglePanel("active-connections");
    }
    void nextTick(() => activeConnectionsRef.value?.refresh?.());
  },
  expandedChange: handleExplorerExpandedChange,
  newQuery: (p?: Parameters<typeof createNewQuery>[0]) => createNewQuery(p),
  openTable: openTableTab,
  openTableDetails: openTableDetailsTab,
  copyTable: handleCopyTable,
  pasteTable: openPasteTable,
  disconnected: closeTableTabsForConnection,
  txRolledBack: (connectionId: string) => {
    delete txStatusByConn[connectionId];
  },
  refresh,
  openQuery: openSavedQueryTab,
  deleteQuery: deleteSavedQuery,
  openPage: openNotebookPageTab,
  pageDeleted: closeNotebookPageTab,
  openFile: openSqlFileTab,
  openSnapshot: openSnapshotTab,
};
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
        <img src="/logo.png" alt="DBNote" class="w-5 h-5 rounded object-contain" />
        <h1 class="text-xs font-semibold tracking-tight">DBNote</h1>
        <span class="text-[11px] font-mono px-1.5 py-0.5 rounded dbn-elevated border dbn-border dbn-muted">
          v{{ systemInfo?.version || "0.2.0-beta.4" }}
        </span>
      </div>

      <div v-if="hasDesktopControls" class="flex items-center h-full">
        <button
          type="button"
          aria-label="Minimize"
          class="h-full w-11 flex items-center justify-center dbn-muted hover:opacity-100 dbn-hover transition-colors"
          title="Minimize"
          @click.stop="windowMinimize"
          @dblclick.stop
        >
          <Minus class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          :aria-label="isMaximized ? 'Restore' : 'Maximize'"
          class="h-full w-11 flex items-center justify-center dbn-muted hover:opacity-100 dbn-hover transition-colors"
          :title="isMaximized ? 'Restore' : 'Maximize'"
          @click.stop="windowToggleMaximize"
          @dblclick.stop
        >
          <Copy v-if="isMaximized" class="w-3 h-3" />
          <Square v-else class="w-3 h-3" />
        </button>
        <button
          type="button"
          aria-label="Close"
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
      <nav aria-label="Workspace panels" class="w-11 flex-shrink-0 border-r dbn-border dbn-rail flex flex-col items-center justify-between py-2.5">
        <div class="flex flex-col items-center gap-2">
          <button
            v-for="item in railPanels"
            :key="item.id"
            type="button"
            :aria-label="item.title"
            :aria-pressed="isPanelVisible(item.id)"
            class="w-8 h-8 rounded-md flex items-center justify-center transition-colors"
            :class="
              isPanelVisible(item.id)
                ? 'dbn-elevated border dbn-border opacity-100'
                : 'opacity-45 hover:opacity-85'
            "
            :title="item.title"
            @click="togglePanel(item.id)"
          >
            <AppIcon :name="item.icon" :class="item.activeColor" />
          </button>
        </div>

        <div class="flex flex-col items-center gap-2">
          <button
            type="button"
            aria-label="Tools & Automation Hub"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-muted hover:opacity-90"
            title="Tools &amp; Automation Hub"
            @click="toolsPopupOpen = true"
          >
            <Wrench class="w-4 h-4 dbn-text-warning" />
          </button>
          <button
            type="button"
            aria-label="Appearance & Icon Themes"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-text-violet opacity-80 hover:opacity-100"
            title="Appearance & Icon Themes"
            @click="appearanceDialogOpen = true"
          >
            <AppIcon name="palette" />
          </button>
          <button
            type="button"
            aria-label="Driver Manager"
            class="w-8 h-8 rounded-md flex items-center justify-center text-teal-400 opacity-80 hover:opacity-100"
            title="Driver Manager"
            @click="driversDialogOpen = true"
          >
            <AppIcon name="drivers" />
          </button>
          <button
            type="button"
            aria-label="Keyboard Shortcuts"
            class="w-8 h-8 rounded-md flex items-center justify-center dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Keyboard Shortcuts (F1)"
            @click="shortcutsDialogOpen = true"
          >
            <Keyboard class="w-4 h-4" />
          </button>
        </div>
      </nav>

      <!-- Outer Column + Bottom Dock Wrapper -->
      <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
        <div class="flex-1 flex min-w-0 min-h-0 overflow-hidden">
          <!-- Zone: LEFT -->
          <DockPanelContent
            zone="left"
            :panels="panelsInZone('left')"
            :size="effectiveZoneSize('left')"
            v-bind="dockCommonProps"
            v-on="dockCommonListeners"
            @resize="setZoneSize('left', $event)"
          />

          <!-- Zone: INNER-LEFT -->
          <DockPanelContent
            zone="inner-left"
            :panels="panelsInZone('inner-left')"
            :size="effectiveZoneSize('inner-left')"
            v-bind="dockCommonProps"
            v-on="dockCommonListeners"
            @resize="setZoneSize('inner-left', $event)"
          />

          <!-- CENTER CONTENT AREA (Tabs + Active View + Inner-Bottom) -->
          <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden dbn-canvas">
            <div class="flex-1 flex flex-col min-w-0 min-h-0 p-1 overflow-hidden">
              <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden dbn-panel-card border dbn-border dbn-panel">
            <!-- Tab Bar INSIDE Center Content Area -->
            <div
              v-if="tabs.length > 0"
              class="h-9 border-b dbn-border dbn-panel px-1.5 flex items-center gap-1 flex-shrink-0"
            >
              <div
                ref="tabStripRef"
                role="tablist"
                aria-label="Open workspace tabs"
                class="flex-1 min-w-0 h-full flex items-center gap-1 overflow-x-auto overflow-y-hidden dbn-no-scrollbar"
                @wheel.prevent="handleTabStripWheel"
                @contextmenu.prevent="openTabStripMenu($event)"
              >
                <div
                  v-for="tab in tabs"
                  :key="tab.id"
                  :ref="(el) => setTabElRef(tab.id, el)"
                  draggable="true"
                  class="group relative h-7 flex items-center rounded text-xs flex-shrink-0 border whitespace-nowrap select-none cursor-grab active:cursor-grabbing transition-colors"
                  :class="[
                    activeTab?.id === tab.id
                      ? 'dbn-elevated dbn-accent-active font-medium'
                      : 'border-transparent dbn-muted hover:opacity-95 dbn-hover-subtle',
                    draggedTabId === tab.id ? 'opacity-45' : '',
                  ]"
                  @dragstart="onTabDragStart($event, tab.id)"
                  @dragover="onTabDragOver($event, tab.id)"
                  @drop="onTabDrop($event, tab.id)"
                  @dragend="onTabDragEnd"
                  @auxclick.middle.prevent="closeTab(tab.id)"
                  @contextmenu.prevent.stop="openTabMenu($event, tab.id)"
                >
                  <span
                    v-if="tabDropTarget?.id === tab.id"
                    aria-hidden="true"
                    class="pointer-events-none absolute top-0.5 bottom-0.5 w-0.5 rounded-full z-20"
                    :class="tabDropTarget.position === 'before' ? '-left-1' : '-right-1'"
                    style="background-color: var(--dbn-accent)"
                  />
                  <button
                    type="button"
                    role="tab"
                    :aria-selected="activeTab?.id === tab.id"
                    :title="tab.title"
                    class="flex items-center gap-1.5 pl-2.5 pr-1 h-full min-w-0"
                    @click="activeTabId = tab.id"
                    @keydown="onTabKeydown($event, tab.id)"
                  >
                    <AppIcon v-if="tab.kind === 'table'" name="table" size-class="w-3.5 h-3.5 dbn-text-success flex-shrink-0" />
                    <AppIcon v-else-if="tab.kind === 'notebook-page'" name="notebook" size-class="w-3.5 h-3.5 dbn-text-indigo flex-shrink-0" />
                    <AppIcon v-else name="query" size-class="w-3.5 h-3.5 dbn-text-info flex-shrink-0" />
                    <span class="max-w-[200px] truncate">{{ tab.title }}</span>
                  </button>
                  <button
                    type="button"
                    :aria-label="`Close ${tab.title}`"
                    class="w-6 h-6 flex items-center justify-center rounded hover:text-[var(--dbn-danger)] dbn-hover mr-0.5 flex-shrink-0 transition-opacity"
                    :class="
                      activeTab?.id === tab.id
                        ? 'opacity-100'
                        : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100'
                    "
                    @click.stop="closeTab(tab.id)"
                  >
                    <X class="w-3 h-3" />
                  </button>
                </div>
              </div>
              <button
                type="button"
                aria-label="New Query"
                title="New Query"
                class="w-7 h-7 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] flex-shrink-0 transition-colors"
                @click="createNewQuery()"
              >
                <Plus class="w-3.5 h-3.5" />
              </button>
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
                :driver="connections.find((c) => c.id === activeTab?.connectionId)?.driver"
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
                :connection-name="connections.find((c) => c.id === activeTab.connectionId)?.name"
                :environment="connections.find((c) => c.id === activeTab.connectionId)?.environment"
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

              <QueryTabView
                v-else
                :key="activeTab.id"
                :tab="activeTab"
                :active-connection-id="activeConnectionId"
                :active-connection="activeConnection"
                :connection-options="connectionOptions"
                :active-tx="activeTx"
                @run="runQueryTab($event)"
                @cancel="cancelQueryTab()"
                @save="saveCurrentSqlFile()"
                @persist-title="persistActiveSavedQuery(activeTab)"
                @update-title="activeTab.title = $event"
                @select-server="onSelectQueryServer($event)"
                @update-database="activeTab.database = $event"
                @update-sql="activeTab.sql = $event"
                @toggle-tx="toggleManualTx"
                @commit-tx="commitManualTx"
                @rollback-tx="rollbackManualTx"
                @export-to-table="openExportRowsToTable($event)"
                @clear-result="activeTab.result = null; activeTab.error = null"
                @open-table="openTableTab($event)"
              />
            </main>
              </div>
            </div>

            <!-- Zone: INNER-BOTTOM -->
            <DockPanelContent
              zone="inner-bottom"
              orientation="horizontal"
              :panels="panelsInZone('inner-bottom')"
              :size="effectiveZoneSize('inner-bottom')"
              v-bind="dockCommonProps"
              v-on="dockCommonListeners"
              @resize="setZoneSize('inner-bottom', $event)"
            />
          </div>

          <!-- Zone: INNER-RIGHT -->
          <DockPanelContent
            zone="inner-right"
            :panels="panelsInZone('inner-right')"
            :size="effectiveZoneSize('inner-right')"
            v-bind="dockCommonProps"
            v-on="dockCommonListeners"
            @resize="setZoneSize('inner-right', $event)"
          />

          <!-- Zone: RIGHT -->
          <DockPanelContent
            zone="right"
            :panels="panelsInZone('right')"
            :size="effectiveZoneSize('right')"
            v-bind="dockCommonProps"
            v-on="dockCommonListeners"
            @resize="setZoneSize('right', $event)"
          />
        </div>

        <!-- Zone: BOTTOM -->
        <DockPanelContent
          zone="bottom"
          orientation="horizontal"
          :panels="panelsInZone('bottom')"
          :size="effectiveZoneSize('bottom')"
          v-bind="dockCommonProps"
          v-on="dockCommonListeners"
          @resize="setZoneSize('bottom', $event)"
        />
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
        <span v-if="activeTx?.inTransaction" class="dbn-text-warning flex-shrink-0">
          Manual Tx ({{ activeTx.pendingStatements }} pending)
        </span>
        <span v-if="shortcutNotice" class="dbn-text-warning truncate">
          {{ shortcutNotice }}
        </span>
        <span
          v-if="copiedTableWithName"
          class="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-sky-500/15 dbn-text-info border border-sky-500/30 truncate max-w-[360px]"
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
          class="px-2 py-0.5 rounded dbn-hover-subtle inline-flex items-center gap-1 transition-colors"
          :class="runningJobsCount > 0 ? 'dbn-text-info font-medium' : ''"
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
          <span>DBNote v{{ systemInfo?.version || "0.2.0-beta.4" }}</span>
          <span
            v-if="availableUpdate?.updateAvailable"
            class="px-1.5 py-0.5 rounded-full bg-sky-500/20 dbn-text-info text-[11px] font-sans font-medium"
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
    <AppContextMenu
      :open="tabMenu.open"
      :x="tabMenu.x"
      :y="tabMenu.y"
      :items="tabMenuItems"
      @close="tabMenu.open = false"
      @select="handleTabMenuSelect"
    />
    <ShortcutsModal :open="shortcutsDialogOpen" @close="shortcutsDialogOpen = false" />
    <AppConfirmDialog />
    <AppTooltip />
  </div>
</template>
