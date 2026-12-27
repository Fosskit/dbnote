<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Expand,
  Loader2,
  Maximize2,
  MessageSquareCode,
  Minimize2,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
  Square,
  WrapText,
  X,
} from "lucide-vue-next";
import type { ConnectionConfig, QueryResult, TransactionStatus } from "../../lib/api";
import AppContextMenu, { type ContextMenuItem } from "../../components/ui/AppContextMenu.vue";
import AppIcon from "../../components/ui/AppIcon.vue";
import AppSelect, { type SelectOption } from "../../components/ui/AppSelect.vue";
import SqlCodeEditor from "../editor/SqlCodeEditor.vue";
import { useSchemaCache } from "../editor/useSchemaCache";
import { isConnected } from "../../composables/useConnectionState";
import { formatCellText, formatRowAsCsv, formatRowAsJson, formatRowAsSqlInsert } from "../../lib/rowCopyUtils";

export interface QueryTabState {
  id: string;
  title: string;
  connectionId: string;
  database?: string;
  savedQueryId?: string;
  sql?: string;
  result?: QueryResult | null;
  error?: string | null;
  running?: boolean;
}

const props = defineProps<{
  tab: QueryTabState;
  activeConnectionId: string;
  activeConnection: ConnectionConfig | null;
  connectionOptions: SelectOption<string>[];
  activeTx: TransactionStatus | null;
}>();

const emit = defineEmits<{
  run: [overrideSql?: string];
  cancel: [];
  save: [];
  persistTitle: [];
  updateTitle: [title: string];
  selectServer: [connectionId: string];
  updateDatabase: [database: string | undefined];
  updateSql: [sql: string];
  toggleTx: [];
  commitTx: [];
  rollbackTx: [];
  exportToTable: [payload: { columns: string[]; rows: any[][]; connectionId: string; database?: string }];
  clearResult: [];
  openTable: [payload: { connectionId: string; database?: string; tableName: string }];
}>();

const queryEditorRef = ref<InstanceType<typeof SqlCodeEditor> | null>(null);
const workbenchRef = ref<HTMLElement | null>(null);
const resultFilter = ref("");
const resultSortCol = ref<number | null>(null);
const resultSortDir = ref<"asc" | "desc">("asc");
const resultTableWrapRef = ref<HTMLElement | null>(null);
const resultScrollTop = ref(0);
const resultViewportHeight = ref(400);
const RESULT_ROW_HEIGHT = 28;
const RESULT_OVERSCAN = 20;
const { getCached: getCachedSchema } = useSchemaCache();

// Split-pane & inspection state
const resultsHeight = ref(280);
const resultsMaximized = ref(false);
const selectedCell = ref<{ row: number; col: string; value: unknown } | null>(null);
const copiedCell = ref(false);
const copiedError = ref(false);

let activeMove: ((e: PointerEvent) => void) | null = null;
let activeUp: (() => void) | null = null;

function stopResultsResize() {
  if (activeMove) window.removeEventListener("pointermove", activeMove);
  if (activeUp) {
    window.removeEventListener("pointerup", activeUp);
    window.removeEventListener("pointercancel", activeUp);
    window.removeEventListener("blur", activeUp);
  }
  activeMove = null;
  activeUp = null;
  document.body.style.userSelect = "";
}

function clampResultsHeight(next: number): number {
  const maxH = workbenchRef.value ? Math.max(220, Math.floor(workbenchRef.value.clientHeight * 0.75)) : 560;
  return Math.max(140, Math.min(maxH, Math.round(next)));
}

function startResultsResize(event: PointerEvent) {
  event.preventDefault();
  const startY = event.clientY;
  const startH = resultsHeight.value;
  document.body.style.userSelect = "none";

  activeMove = (moveEvent: PointerEvent) => {
    const delta = startY - moveEvent.clientY;
    resultsHeight.value = clampResultsHeight(startH + delta);
  };

  activeUp = () => {
    stopResultsResize();
  };

  window.addEventListener("pointermove", activeMove);
  window.addEventListener("pointerup", activeUp);
  window.addEventListener("pointercancel", activeUp);
  window.addEventListener("blur", activeUp);
}

function onSeparatorKeydown(event: KeyboardEvent) {
  if (event.key === "ArrowUp") {
    event.preventDefault();
    resultsHeight.value = clampResultsHeight(resultsHeight.value + 24);
  } else if (event.key === "ArrowDown") {
    event.preventDefault();
    resultsHeight.value = clampResultsHeight(resultsHeight.value - 24);
  }
}

onBeforeUnmount(() => {
  stopResultsResize();
});

const ROW_NUM_COL_WIDTH = 52;
const columnWidths = ref<number[]>([]);

function computeInitialColumnWidths(result: QueryResult | null | undefined): number[] {
  if (!result || result.columns.length === 0) return [];
  const sampleCount = Math.min(result.rows.length, 200);
  return result.columns.map((col, cIdx) => {
    const headerW = col.length * 7.5 + 38;
    let cellW = 0;
    for (let r = 0; r < sampleCount; r++) {
      const val = result.rows[r]?.[cIdx];
      if (val !== null && val !== undefined) {
        const w = Math.min(44, String(val).length) * 7.4 + 28;
        if (w > cellW) cellW = w;
      }
    }
    return Math.max(96, Math.min(320, Math.round(Math.max(headerW, cellW))));
  });
}

watch(
  () => props.tab.result,
  (res) => {
    columnWidths.value = computeInitialColumnWidths(res);
  },
  { immediate: true },
);

const totalTableWidth = computed(
  () => ROW_NUM_COL_WIDTH + columnWidths.value.reduce((sum, w) => sum + w, 0),
);

function startColResize(event: PointerEvent, colIdx: number) {
  event.preventDefault();
  event.stopPropagation();
  const startX = event.clientX;
  const startW = columnWidths.value[colIdx] ?? 140;
  document.body.style.userSelect = "none";

  activeMove = (moveEvent: PointerEvent) => {
    const delta = moveEvent.clientX - startX;
    columnWidths.value[colIdx] = Math.max(64, Math.min(800, Math.round(startW + delta)));
  };

  activeUp = () => {
    stopResultsResize();
  };

  window.addEventListener("pointermove", activeMove);
  window.addEventListener("pointerup", activeUp);
  window.addEventListener("pointercancel", activeUp);
  window.addEventListener("blur", activeUp);
}

const hasResultsPane = computed(() => Boolean(props.tab.running || props.tab.error || props.tab.result));

const activeDatabaseOptions = computed<SelectOption<string>[]>(() => {
  const cid = props.tab.connectionId || props.activeConnectionId;
  if (!cid) return [{ value: "", label: "No database" }];
  const cached = getCachedSchema(cid);
  const dbs = cached?.databases ?? [];
  return [{ value: "", label: "Select database..." }, ...dbs.map((d) => ({ value: d, label: d }))];
});

const activeConnDisconnected = computed(() => {
  const cid = props.tab.connectionId || props.activeConnectionId;
  return Boolean(cid && !isConnected(cid));
});

const filteredResultRows = computed(() => {
  const res = props.tab.result;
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

watch(
  () => [props.tab.result, resultFilter.value] as const,
  () => {
    resultScrollTop.value = 0;
    selectedCell.value = null;
    if (resultTableWrapRef.value) resultTableWrapRef.value.scrollTop = 0;
  },
);

watch(
  () => props.tab.id,
  () => {
    resultsMaximized.value = false;
    selectedCell.value = null;
  },
);

const virtualResult = computed(() => {
  const rows = filteredResultRows.value;
  const total = rows.length;
  const start = Math.max(0, Math.floor(resultScrollTop.value / RESULT_ROW_HEIGHT) - RESULT_OVERSCAN);
  const visibleCount = Math.ceil(resultViewportHeight.value / RESULT_ROW_HEIGHT) + RESULT_OVERSCAN * 2;
  const end = Math.min(total, start + visibleCount);
  return {
    rows: rows.slice(start, end),
    start,
    topHeight: start * RESULT_ROW_HEIGHT,
    bottomHeight: Math.max(0, (total - end) * RESULT_ROW_HEIGHT),
  };
});

function onResultTableScroll(ev: Event) {
  const el = ev.target as HTMLElement | null;
  if (!el) return;
  resultScrollTop.value = el.scrollTop;
  if (el.clientHeight > 0) resultViewportHeight.value = el.clientHeight;
}

function toggleResultSort(colIdx: number) {
  if (resultSortCol.value === colIdx) {
    resultSortDir.value = resultSortDir.value === "asc" ? "desc" : "asc";
  } else {
    resultSortCol.value = colIdx;
    resultSortDir.value = "asc";
  }
}

function isNumericCell(val: unknown): boolean {
  if (typeof val === "number") return Number.isFinite(val);
  return false;
}

function selectCell(rowIdx: number, colName: string, value: unknown) {
  selectedCell.value = { row: rowIdx + 1, col: colName, value };
  copiedCell.value = false;
}

async function copySelectedCell() {
  if (!selectedCell.value) return;
  const text = selectedCell.value.value === null || selectedCell.value.value === undefined
    ? "NULL"
    : String(selectedCell.value.value);
  await navigator.clipboard?.writeText(text).catch(() => undefined);
  copiedCell.value = true;
  setTimeout(() => {
    copiedCell.value = false;
  }, 1500);
}

async function copyErrorText() {
  if (!props.tab.error) return;
  await navigator.clipboard?.writeText(props.tab.error).catch(() => undefined);
  copiedError.value = true;
  setTimeout(() => {
    copiedError.value = false;
  }, 1500);
}

function closeResults() {
  resultsMaximized.value = false;
  selectedCell.value = null;
  resultFilter.value = "";
  emit("clearResult");
}

function exportQueryResult(format: "csv" | "json") {
  const res = props.tab.result;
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

const resultMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  colIdx: number | null;
  row: unknown[] | null;
  cellValue: unknown;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, colIdx: null, row: null, cellValue: null, items: [] });

function openResultHeaderMenu(ev: MouseEvent, colIdx: number) {
  resultMenu.colIdx = colIdx;
  resultMenu.row = null;
  resultMenu.cellValue = null;
  resultMenu.x = ev.clientX;
  resultMenu.y = ev.clientY;
  resultMenu.items = [
    { id: "sort-asc", label: "Sort Ascending", icon: "filter" },
    { id: "sort-desc", label: "Sort Descending", icon: "filter" },
    { id: "clear-sort", label: "Clear Sort", disabled: resultSortCol.value === null },
    { id: "div-col", label: "", divider: true },
    { id: "copy-col-name", label: "Copy Column Name", icon: "copy" },
    { id: "copy-col-values", label: "Copy Column Values", icon: "copy" },
  ];
  resultMenu.open = true;
}

function openResultCellMenu(ev: MouseEvent, absRowIdx: number, colIdx: number, row: unknown[], cell: unknown) {
  const colName = props.tab.result?.columns[colIdx] ?? "";
  selectCell(absRowIdx, colName, cell);
  resultMenu.colIdx = colIdx;
  resultMenu.row = row;
  resultMenu.cellValue = cell;
  resultMenu.x = ev.clientX;
  resultMenu.y = ev.clientY;
  resultMenu.items = [
    { id: "copy-cell", label: "Copy Cell Value", icon: "copy" },
    { id: "copy-row-json", label: "Copy Row as JSON", icon: "copy" },
    { id: "copy-row-csv", label: "Copy Row as CSV", icon: "copy" },
    { id: "copy-row-sql", label: "Copy Row as SQL INSERT", icon: "copy" },
    { id: "div-flt", label: "", divider: true },
    { id: "filter-val", label: "Filter by This Value", icon: "filter" },
    { id: "clear-filter", label: "Clear Filter", disabled: !resultFilter.value },
    { id: "sort-asc", label: "Sort Column Ascending" },
    { id: "sort-desc", label: "Sort Column Descending" },
    { id: "div-exp", label: "", divider: true },
    {
      id: "export-sub",
      label: "Export",
      icon: "download",
      children: [
        { id: "export-csv", label: "Export CSV", icon: "download" },
        { id: "export-json", label: "Export JSON", icon: "download" },
        { id: "export-table", label: "Export to Table", icon: "database" },
      ],
    },
    { id: "toggle-max", label: resultsMaximized.value ? "Restore Results Pane" : "Maximize Results Pane" },
  ];
  resultMenu.open = true;
}

function openResultPanelMenu(ev: MouseEvent) {
  resultMenu.colIdx = null;
  resultMenu.row = null;
  resultMenu.cellValue = null;
  resultMenu.x = ev.clientX;
  resultMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [];
  if (props.tab.error) {
    items.push({ id: "copy-error", label: "Copy Error", icon: "copy" });
  }
  if (props.tab.result) {
    items.push(
      { id: "export-csv", label: "Export CSV", icon: "download" },
      { id: "export-json", label: "Export JSON", icon: "download" },
    );
  }
  if (items.length > 0) items.push({ id: "div-pane", label: "", divider: true });
  items.push({ id: "toggle-max", label: resultsMaximized.value ? "Restore Results Pane" : "Maximize Results Pane" });
  if (!props.tab.running) {
    items.push({ id: "close-results", label: "Close Results", icon: "trash", danger: true });
  }
  resultMenu.items = items;
  resultMenu.open = true;
}

async function onSelectResultMenu(id: string) {
  const res = props.tab.result;
  const colIdx = resultMenu.colIdx;
  const row = resultMenu.row;

  if (id === "sort-asc" && colIdx !== null) {
    resultSortCol.value = colIdx;
    resultSortDir.value = "asc";
  } else if (id === "sort-desc" && colIdx !== null) {
    resultSortCol.value = colIdx;
    resultSortDir.value = "desc";
  } else if (id === "clear-sort") {
    resultSortCol.value = null;
  } else if (id === "copy-col-name" && colIdx !== null && res) {
    await navigator.clipboard?.writeText(res.columns[colIdx] ?? "").catch(() => undefined);
  } else if (id === "copy-col-values" && colIdx !== null) {
    const vals = filteredResultRows.value.map((r) => formatCellText(r[colIdx])).join("\n");
    await navigator.clipboard?.writeText(vals).catch(() => undefined);
  } else if (id === "copy-cell") {
    await navigator.clipboard?.writeText(formatCellText(resultMenu.cellValue)).catch(() => undefined);
  } else if (id === "copy-row-json" && row && res) {
    await navigator.clipboard?.writeText(formatRowAsJson(res.columns, row)).catch(() => undefined);
  } else if (id === "copy-row-csv" && row && res) {
    await navigator.clipboard?.writeText(formatRowAsCsv(res.columns, row)).catch(() => undefined);
  } else if (id === "copy-row-sql" && row && res) {
    await navigator.clipboard?.writeText(formatRowAsSqlInsert("query_result", res.columns, row)).catch(() => undefined);
  } else if (id === "filter-val") {
    resultFilter.value = resultMenu.cellValue === null || resultMenu.cellValue === undefined ? "" : String(resultMenu.cellValue);
  } else if (id === "clear-filter") {
    resultFilter.value = "";
  } else if (id === "export-csv") {
    exportQueryResult("csv");
  } else if (id === "export-json") {
    exportQueryResult("json");
  } else if (id === "export-table" && res) {
    emit("exportToTable", {
      columns: res.columns,
      rows: filteredResultRows.value,
      connectionId: props.tab.connectionId || props.activeConnectionId,
      database: props.tab.database,
    });
  } else if (id === "copy-error") {
    await copyErrorText();
  } else if (id === "toggle-max") {
    resultsMaximized.value = !resultsMaximized.value;
  } else if (id === "close-results") {
    closeResults();
  }
}
</script>

<template>
  <div class="flex-1 min-h-0 flex flex-col">
    <!-- Refined Two-Zone Workbench Header -->
    <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-panel text-xs flex-shrink-0">
      <!-- Left: Execution Context -->
      <div class="flex items-center gap-2 flex-wrap min-w-0">
        <input
          v-if="tab.savedQueryId"
          :value="tab.title"
          aria-label="Query title"
          class="h-7 rounded border border-transparent hover:border-[var(--dbn-border)] focus:border-[var(--dbn-accent)] bg-transparent focus:bg-[var(--dbn-input)] px-2 text-xs font-semibold w-36 focus:outline-none transition-colors"
          placeholder="Query title..."
          @input="emit('updateTitle', ($event.target as HTMLInputElement).value)"
          @blur="emit('persistTitle')"
        />

        <div class="flex items-center gap-1.5 flex-wrap">
          <div class="flex items-center gap-1.5">
            <AppIcon name="server" size-class="w-3.5 h-3.5 dbn-text-info flex-shrink-0" />
            <div class="w-40">
              <AppSelect
                :model-value="tab.connectionId"
                :options="connectionOptions"
                placeholder="Select server..."
                @update:model-value="emit('selectServer', String($event))"
              />
            </div>
          </div>

          <span class="dbn-muted select-none hidden sm:inline">/</span>

          <div class="flex items-center gap-1.5">
            <AppIcon name="database" size-class="w-3.5 h-3.5 dbn-text-violet flex-shrink-0" />
            <div class="w-40">
              <AppSelect
                :model-value="tab.database ?? ''"
                :options="activeDatabaseOptions"
                placeholder="Select database..."
                @update:model-value="emit('updateDatabase', String($event) || undefined)"
              />
            </div>
          </div>
        </div>

        <button
          v-if="(tab.connectionId || activeConnectionId) && activeConnection?.driver !== 'redis'"
          type="button"
          class="h-7 inline-flex items-center gap-1 px-2 rounded dbn-hover text-[11px] dbn-muted hover:text-[var(--dbn-text)] tabular-nums transition-colors"
          title="Refresh cached databases, tables &amp; columns"
          @click="queryEditorRef?.refreshSchema()"
        >
          <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': queryEditorRef?.refreshingSchema }" />
          <span>{{ (queryEditorRef?.cachedTableCount ?? 0) > 0 ? `${queryEditorRef?.cachedTableCount} tables` : "Schema" }}</span>
        </button>

        <span
          v-if="activeConnection?.environment === 'prod'"
          class="inline-flex items-center gap-1 px-2 py-0.5 rounded border dbn-badge-prod font-semibold text-[11px] uppercase tracking-wider"
          title="Connected to PRODUCTION server — write/destructive queries require confirmation"
        >
          <AppIcon name="shield" size-class="w-3 h-3 dbn-text-danger" /> PRODUCTION
        </span>

        <span
          v-if="activeConnDisconnected"
          class="inline-flex items-center gap-1 px-2 py-0.5 rounded border dbn-alert-warning font-medium text-[11px]"
          title="Connection is disconnected — connect in the Connections panel to run queries"
        >
          <AppIcon name="unlink" size-class="w-3 h-3" /> Disconnected
        </span>
      </div>

      <!-- Right: Editor Tools + Transaction + Primary Action -->
      <div class="flex items-center gap-1.5 flex-wrap">
        <div class="flex items-center gap-0.5 px-1 py-0.5 rounded-md dbn-surface-subtle border dbn-border">
          <button
            type="button"
            aria-label="Find and Replace"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Find &amp; Replace (Ctrl+F / Ctrl+R)"
            @click="queryEditorRef?.openFind()"
          >
            <Search class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Toggle Comment"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Toggle Comment (Ctrl+/)"
            @click="queryEditorRef?.toggleComment()"
          >
            <MessageSquareCode class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Duplicate Line"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Duplicate Line (Ctrl+D)"
            @click="queryEditorRef?.duplicateLine()"
          >
            <Copy class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Expand Smart Selection"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Expand Smart Selection (Alt+Up)"
            @click="queryEditorRef?.expandSelection()"
          >
            <Expand class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Select Statement"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Select Statement (Ctrl+Shift+L)"
            @click="queryEditorRef?.selectStatement()"
          >
            <WrapText class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Format SQL"
            class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] transition-colors"
            title="Format SQL (Shift+Alt+F)"
            @click="queryEditorRef?.format()"
          >
            <Sparkles class="w-3.5 h-3.5" />
          </button>
        </div>

        <div class="w-px h-4 dbn-divider mx-0.5" />

        <button
          type="button"
          class="h-7 px-2 rounded border dbn-border text-[11px] dbn-hover transition-colors"
          :class="activeTx?.inTransaction ? 'dbn-alert-warning font-medium' : 'dbn-muted hover:text-[var(--dbn-text)]'"
          title="Toggle manual transaction mode"
          @click="emit('toggleTx')"
        >
          Tx: {{ activeTx?.inTransaction ? `Manual (${activeTx.pendingStatements})` : "Auto" }}
        </button>

        <template v-if="activeTx?.inTransaction">
          <button
            type="button"
            class="h-7 px-2 rounded dbn-btn-success inline-flex items-center gap-1 text-[11px] font-medium"
            @click="emit('commitTx')"
          >
            <Check class="w-3 h-3" /> Commit
          </button>
          <button
            type="button"
            class="h-7 px-2 rounded border dbn-border dbn-hover inline-flex items-center gap-1 text-[11px]"
            @click="emit('rollbackTx')"
          >
            <RotateCcw class="w-3 h-3" /> Rollback
          </button>
        </template>

        <button
          type="button"
          class="h-7 px-2.5 rounded border dbn-border dbn-hover inline-flex items-center gap-1 transition-colors"
          title="Save Query"
          @click="emit('save')"
        >
          <AppIcon name="save" size-class="w-3.5 h-3.5" />
          <span>Save</span>
        </button>

        <button
          v-if="tab.running"
          type="button"
          class="h-7 px-3 rounded dbn-btn-danger font-medium inline-flex items-center gap-1.5"
          @click="emit('cancel')"
        >
          <Loader2 class="w-3.5 h-3.5 animate-spin" />
          <span>Cancel</span>
        </button>
        <button
          v-else
          type="button"
          class="h-7 px-3 rounded dbn-accent-btn font-medium inline-flex items-center gap-1.5"
          title="Run query (Ctrl+Enter)"
          @click="emit('run')"
        >
          <AppIcon name="play" size-class="w-3.5 h-3.5" />
          <span>Run</span>
          <kbd class="hidden xl:inline text-[11px] font-mono ml-0.5">Ctrl+↵</kbd>
        </button>
      </div>
    </div>

    <!-- Split Workbench: SQL Editor + Resizable Results Pane -->
    <div ref="workbenchRef" class="flex-1 min-h-0 flex flex-col overflow-hidden">
      <SqlCodeEditor
        v-show="!resultsMaximized"
        ref="queryEditorRef"
        :key="tab.id"
        class="flex-1 min-h-[120px]"
        :model-value="tab.sql ?? ''"
        :connection-id="tab.connectionId || activeConnectionId"
        :database="tab.database"
        :driver="activeConnection?.driver ?? 'sqlite'"
        :show-toolbar="false"
        flush
        min-height="120px"
        @update:model-value="emit('updateSql', $event)"
        @run="emit('run', $event)"
        @blur="emit('persistTitle')"
        @open-table="emit('openTable', $event)"
      />

      <!-- Horizontal Split Handle -->
      <div
        v-if="hasResultsPane && !resultsMaximized"
        role="separator"
        aria-orientation="horizontal"
        aria-label="Resize results pane"
        tabindex="0"
        title="Drag to resize results pane"
        class="h-1.5 flex-shrink-0 cursor-row-resize touch-none flex items-center justify-center border-t dbn-border dbn-elevated hover:bg-[var(--dbn-accent)]/35 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--dbn-accent)] transition-colors"
        @pointerdown="startResultsResize"
        @keydown="onSeparatorKeydown"
      >
        <span class="w-8 h-0.5 rounded-full dbn-divider" />
      </div>

      <!-- Flush Results / Execution Pane -->
      <section
        v-if="hasResultsPane"
        aria-label="Query results"
        :aria-busy="tab.running ? 'true' : 'false'"
        class="flex-shrink-0 border-t dbn-border dbn-panel flex flex-col min-h-0 overflow-hidden"
        :style="resultsMaximized ? { flex: '1 1 0%' } : { height: `${resultsHeight}px` }"
        @contextmenu.prevent="openResultPanelMenu($event)"
      >
        <!-- Results Header Bar -->
        <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-elevated text-[11px] flex-shrink-0">
          <div class="flex items-center gap-2 min-w-0">
            <template v-if="tab.running">
              <Loader2 class="w-3.5 h-3.5 animate-spin dbn-text-info flex-shrink-0" />
              <span class="font-medium">Running query...</span>
            </template>
            <template v-else-if="tab.error">
              <AlertCircle class="w-3.5 h-3.5 dbn-text-danger flex-shrink-0" />
              <span class="font-medium dbn-text-danger">Query failed</span>
            </template>
            <template v-else-if="tab.result">
              <CheckCircle2 class="w-3.5 h-3.5 dbn-text-success flex-shrink-0" />
              <span class="tabular-nums dbn-muted">
                <strong class="font-medium text-[var(--dbn-text)]">
                  {{
                    resultFilter.trim()
                      ? `${filteredResultRows.length.toLocaleString()} / ${tab.result.rowCount.toLocaleString()}`
                      : tab.result.rowCount.toLocaleString()
                  }}
                </strong>
                rows · {{ tab.result.executionTimeMs }} ms
              </span>
            </template>

            <div v-if="tab.result && tab.result.columns.length > 0" class="relative w-48 ml-1">
              <Search class="w-3 h-3 dbn-muted absolute left-2 top-1.5 pointer-events-none" />
              <input
                v-model="resultFilter"
                aria-label="Filter result rows"
                class="w-full h-6 rounded border dbn-border dbn-input pl-6 pr-6 text-[11px]"
                placeholder="Filter rows..."
              />
              <button
                v-if="resultFilter"
                type="button"
                aria-label="Clear filter"
                class="absolute right-0 top-0 w-6 h-6 flex items-center justify-center rounded dbn-muted hover:text-[var(--dbn-text)]"
                @click="resultFilter = ''"
              >
                <X class="w-3 h-3" />
              </button>
            </div>
          </div>

          <div class="flex items-center gap-1.5">
            <template v-if="tab.result && tab.result.columns.length > 0">
              <button
                type="button"
                class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel dbn-hover inline-flex items-center gap-1"
                @click="exportQueryResult('csv')"
              >
                <Download class="w-3 h-3" /> CSV
              </button>
              <button
                type="button"
                class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel dbn-hover inline-flex items-center gap-1"
                @click="exportQueryResult('json')"
              >
                <Download class="w-3 h-3" /> JSON
              </button>
              <button
                type="button"
                class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel dbn-hover inline-flex items-center gap-1"
                @click="
                  emit('exportToTable', {
                    columns: tab.result.columns,
                    rows: filteredResultRows,
                    connectionId: tab.connectionId || activeConnectionId,
                    database: tab.database,
                  })
                "
              >
                <AppIcon name="database" size-class="w-3 h-3 dbn-text-info" /> Export to Table
              </button>
            </template>

            <button
              type="button"
              :aria-label="resultsMaximized ? 'Restore results pane' : 'Maximize results pane'"
              :title="resultsMaximized ? 'Restore results pane' : 'Maximize results pane'"
              class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)]"
              @click="resultsMaximized = !resultsMaximized"
            >
              <Minimize2 v-if="resultsMaximized" class="w-3.5 h-3.5" />
              <Maximize2 v-else class="w-3.5 h-3.5" />
            </button>

            <button
              v-if="!tab.running"
              type="button"
              aria-label="Close query results"
              title="Close results"
              class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-danger)]"
              @click="closeResults"
            >
              <X class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        <!-- Error Body -->
        <div v-if="tab.error" class="flex-1 overflow-auto p-3">
          <div class="rounded-md border dbn-alert-error p-3 flex items-start justify-between gap-3 text-xs">
            <div class="flex items-start gap-2 min-w-0">
              <AlertCircle class="w-4 h-4 flex-shrink-0 mt-0.5" />
              <pre class="font-mono whitespace-pre-wrap break-words select-text">{{ tab.error }}</pre>
            </div>
            <button
              type="button"
              class="min-h-6 px-2 py-0.5 rounded border border-current/30 hover:opacity-85 text-[11px] flex-shrink-0 inline-flex items-center gap-1"
              @click="copyErrorText"
            >
              <Copy class="w-3 h-3" />
              <span>{{ copiedError ? "Copied" : "Copy" }}</span>
            </button>
          </div>
        </div>

        <!-- Running Placeholder -->
        <div v-else-if="tab.running && !tab.result" class="flex-1 flex flex-col items-center justify-center gap-2 p-6 text-xs dbn-muted">
          <Loader2 class="w-5 h-5 animate-spin dbn-text-info" />
          <span>Executing query against {{ activeConnection?.name || "server" }}...</span>
        </div>

        <!-- Virtualized Result Grid -->
        <template v-else-if="tab.result">
          <div
            ref="resultTableWrapRef"
            class="flex-1 min-h-0 overflow-auto scroll-pt-8"
            @scroll.passive="onResultTableScroll"
          >
            <table
              v-if="tab.result.columns.length > 0"
              class="text-xs border-collapse table-fixed"
              :style="{ width: `${totalTableWidth}px` }"
            >
              <colgroup>
                <col :style="{ width: `${ROW_NUM_COL_WIDTH}px` }" />
                <col
                  v-for="(col, cIdx) in tab.result.columns"
                  :key="col"
                  :style="{ width: `${columnWidths[cIdx] ?? 140}px` }"
                />
              </colgroup>
              <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
                <tr>
                  <th class="px-2.5 py-1.5 text-right font-mono text-[11px] dbn-muted border-r dbn-border select-none">
                    #
                  </th>
                  <th
                    v-for="(col, cIdx) in tab.result.columns"
                    :key="col"
                    :aria-sort="resultSortCol === cIdx ? (resultSortDir === 'asc' ? 'ascending' : 'descending') : 'none'"
                    class="relative px-3 py-1.5 text-left font-medium border-r dbn-border cursor-pointer dbn-hover select-none whitespace-nowrap"
                    @click="toggleResultSort(cIdx)"
                    @contextmenu.prevent.stop="openResultHeaderMenu($event, cIdx)"
                  >
                    <span class="flex items-center gap-1 min-w-0 pr-1.5">
                      <span class="truncate">{{ col }}</span>
                      <ArrowUp v-if="resultSortCol === cIdx && resultSortDir === 'asc'" class="w-3 h-3 dbn-text-info flex-shrink-0" />
                      <ArrowDown v-else-if="resultSortCol === cIdx && resultSortDir === 'desc'" class="w-3 h-3 dbn-text-info flex-shrink-0" />
                    </span>
                    <span
                      class="absolute top-0 right-0 bottom-0 w-1.5 cursor-col-resize touch-none hover:bg-[var(--dbn-accent)]/60"
                      title="Drag to resize column"
                      @click.stop
                      @pointerdown.stop="startColResize($event, cIdx)"
                    />
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="virtualResult.topHeight > 0" aria-hidden="true">
                  <td :colspan="tab.result.columns.length + 1" :style="{ height: `${virtualResult.topHeight}px`, padding: 0, border: 0 }" />
                </tr>
                <tr
                  v-for="(row, idx) in virtualResult.rows"
                  :key="virtualResult.start + idx"
                  class="h-7 border-b dbn-border hover:bg-[var(--dbn-hover-subtle)] transition-colors"
                >
                  <td class="px-2.5 py-1 text-right font-mono text-[11px] dbn-muted tabular-nums border-r dbn-border select-none">
                    {{ virtualResult.start + idx + 1 }}
                  </td>
                  <td
                    v-for="(cell, cIdx) in row"
                    :key="cIdx"
                    class="px-3 py-1 font-mono border-r dbn-border truncate overflow-hidden cursor-pointer"
                    :class="[
                      isNumericCell(cell) ? 'text-right tabular-nums' : '',
                      selectedCell?.row === virtualResult.start + idx + 1 && selectedCell?.col === tab.result.columns[cIdx]
                        ? 'dbn-accent-active'
                        : '',
                    ]"
                    @click="selectCell(virtualResult.start + idx, tab.result.columns[cIdx], cell)"
                    @contextmenu.prevent.stop="openResultCellMenu($event, virtualResult.start + idx, cIdx, row, cell)"
                  >
                    <span v-if="cell === null || cell === undefined" class="dbn-muted italic opacity-75">NULL</span>
                    <template v-else>{{ cell }}</template>
                  </td>
                </tr>
                <tr v-if="virtualResult.bottomHeight > 0" aria-hidden="true">
                  <td :colspan="tab.result.columns.length + 1" :style="{ height: `${virtualResult.bottomHeight}px`, padding: 0, border: 0 }" />
                </tr>
              </tbody>
            </table>
            <div v-else class="p-4 text-xs dbn-muted flex items-center gap-2">
              <CheckCircle2 class="w-4 h-4 dbn-text-success flex-shrink-0" />
              <span>{{ tab.result.message || "Query executed successfully." }}</span>
            </div>
          </div>

          <!-- Slim Cell Value Inspector -->
          <div
            v-if="selectedCell"
            class="h-7 px-3 border-t dbn-border dbn-elevated flex items-center justify-between gap-2 text-[11px] flex-shrink-0"
          >
            <div class="flex items-center gap-2 min-w-0">
              <span class="dbn-muted font-mono flex-shrink-0">R{{ selectedCell.row }} · {{ selectedCell.col }}</span>
              <span class="font-mono truncate select-text">
                {{ selectedCell.value === null || selectedCell.value === undefined ? "NULL" : selectedCell.value }}
              </span>
            </div>
            <button
              type="button"
              class="min-h-6 px-2 rounded border dbn-border dbn-panel dbn-hover inline-flex items-center gap-1 flex-shrink-0"
              @click="copySelectedCell"
            >
              <Copy class="w-3 h-3" />
              <span>{{ copiedCell ? "Copied" : "Copy" }}</span>
            </button>
          </div>
        </template>
      </section>

      <!-- Idle Ready Status Strip -->
      <div
        v-else
        class="h-7 px-3 border-t dbn-border dbn-elevated flex items-center justify-between gap-2 text-xs dbn-muted select-none flex-shrink-0"
      >
        <span class="font-mono truncate">
          {{ (activeConnection?.driver ?? "sqlite").toUpperCase() }}
          <template v-if="tab.database"> · {{ tab.database }}</template>
        </span>
        <span class="hidden sm:inline truncate">
          Ctrl+Enter Run · Ctrl+F Find · Ctrl+R Replace · Ctrl+Click Table
        </span>
      </div>
    </div>

    <AppContextMenu
      :open="resultMenu.open"
      :x="resultMenu.x"
      :y="resultMenu.y"
      :items="resultMenu.items"
      @close="resultMenu.open = false"
      @select="onSelectResultMenu"
    />
  </div>
</template>
