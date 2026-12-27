<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  KeyRound,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  X,
} from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import ProdConfirmDialog from "@/features/connections/ProdConfirmDialog.vue";
import { api, type DriverKind, type TableColumnInfo, type TableRowsPage, type TableRowUpdate } from "@/lib/api";
import { quoteIdent } from "@/features/explorer/explorerSqlTemplates";
import { formatCellText, formatRowAsCsv, formatRowAsJson, formatRowAsSqlInsert, sqlLiteral } from "@/lib/rowCopyUtils";
import TableDetailsTab from "@/features/explorer/TableDetailsTab.vue";

const props = defineProps<{
  connectionId: string;
  connectionName?: string;
  driver?: DriverKind;
  environment?: "dev" | "staging" | "prod";
  database?: string;
  tableName: string;
  initialTab?: "data" | "columns" | "indexes" | "fks" | "triggers" | "ddl";
}>();

const prodConfirm = ref<{ open: boolean; sql: string; risk: "write" | "destructive" }>({
  open: false,
  sql: "",
  risk: "write",
});

const viewTab = ref<"data" | "columns" | "indexes" | "fks" | "triggers" | "ddl">(props.initialTab ?? "data");
watch(() => props.initialTab, (t) => {
  if (t) viewTab.value = t;
});
const loading = ref(false);
const saving = ref(false);
const error = ref<string | null>(null);
const statusMessage = ref<string | null>(null);

const whereClause = ref("");
const orderBy = ref("");
const pageIndex = ref(0);
const pageSize = ref(50);
const rowsPage = ref<TableRowsPage | null>(null);
const columns = ref<TableColumnInfo[]>([]);
let loadSeq = 0;

// Inline editing state
const txMode = ref<"auto" | "manual">("auto");
const selectedRowIndex = ref<number | null>(null);
const rowRefs = new Map<number, HTMLElement>();

function setRowRef(idx: number, el: unknown) {
  if (el instanceof HTMLElement) {
    rowRefs.set(idx, el);
  } else {
    rowRefs.delete(idx);
  }
}

function handleGridKeydown(ev: KeyboardEvent) {
  if (editingCell.value !== null || ev.ctrlKey || ev.metaKey || ev.altKey) return;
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
  const rows = rowsPage.value?.rows;
  if (!rows || rows.length === 0) return;

  let next: number | null = null;
  if (ev.key === "ArrowDown") {
    ev.preventDefault();
    next = selectedRowIndex.value === null ? 0 : Math.min(rows.length - 1, selectedRowIndex.value + 1);
  } else if (ev.key === "ArrowUp") {
    ev.preventDefault();
    next = selectedRowIndex.value === null ? rows.length - 1 : Math.max(0, selectedRowIndex.value - 1);
  } else if (ev.key === "Home") {
    ev.preventDefault();
    next = 0;
  } else if (ev.key === "End") {
    ev.preventDefault();
    next = rows.length - 1;
  }

  if (next !== null) {
    selectedRowIndex.value = next;
    void nextTick(() => {
      rowRefs.get(next)?.scrollIntoView({ block: "nearest" });
    });
  }
}
const editingCell = ref<{ rowIdx: number; colIdx: number } | null>(null);
const editingValue = ref("");
const stagedEdits = reactive<Record<string, unknown>>({});
const autoEditKey = ref<string | null>(null);
const insertedRows = ref<Array<Record<string, unknown>>>([]);
const deletedRowIndices = ref<Set<number>>(new Set());

const pkColumns = computed(() => columns.value.filter((c) => c.primaryKey).map((c) => c.name));
const columnMetaByName = computed(() => {
  const map: Record<string, TableColumnInfo> = {};
  for (const col of columns.value) map[col.name] = col;
  return map;
});

const pendingCount = computed(
  () => Object.keys(stagedEdits).length + insertedRows.value.length + deletedRowIndices.value.size,
);

const totalPages = computed(() => {
  const total = rowsPage.value?.totalRows ?? 0;
  return Math.max(1, Math.ceil(total / pageSize.value));
});

function clearStaged() {
  for (const key of Object.keys(stagedEdits)) delete stagedEdits[key];
  insertedRows.value = [];
  deletedRowIndices.value = new Set();
  editingCell.value = null;
}

async function loadData() {
  const seq = ++loadSeq;
  loading.value = true;
  error.value = null;
  try {
    const [page, cols] = await Promise.all([
      api.fetchTableRows(
        props.connectionId,
        props.tableName,
        pageIndex.value * pageSize.value,
        pageSize.value,
        props.database,
        whereClause.value,
        orderBy.value,
      ),
      api.listColumns(props.connectionId, props.tableName, props.database),
    ]);
    if (seq !== loadSeq) return;
    rowsPage.value = page;
    columns.value = cols;
    clearStaged();
  } catch (err) {
    if (seq === loadSeq) {
      error.value = err instanceof Error ? err.message : String(err);
    }
  } finally {
    if (seq === loadSeq) {
      loading.value = false;
    }
  }
}

function rowWhereKey(row: unknown[]): Record<string, unknown> {
  const cols = rowsPage.value?.columns ?? [];
  const keyCols = pkColumns.value.length > 0 ? pkColumns.value : cols;
  const where: Record<string, unknown> = {};
  for (const colName of keyCols) {
    const idx = cols.indexOf(colName);
    if (idx >= 0) where[colName] = row[idx];
  }
  return where;
}

function cellDisplayValue(rowIdx: number, colIdx: number, raw: unknown): unknown {
  const key = `${rowIdx}:${colIdx}`;
  return key in stagedEdits ? stagedEdits[key] : raw;
}

function isCellEdited(rowIdx: number, colIdx: number): boolean {
  return `${rowIdx}:${colIdx}` in stagedEdits;
}

function startEditCell(rowIdx: number, colIdx: number, currentVal: unknown) {
  editingCell.value = { rowIdx, colIdx };
  editingValue.value = currentVal === null || currentVal === undefined ? "" : String(currentVal);
}

async function applyCellValue(rowIdx: number, colIdx: number, nextVal: unknown) {
  if (!rowsPage.value) return;
  const original = rowsPage.value.rows[rowIdx]?.[colIdx];
  if (original === nextVal || (original !== null && nextVal !== null && String(original) === String(nextVal))) {
    return;
  }

  if (txMode.value === "auto") {
    if (props.environment === "prod") {
      const key = `${rowIdx}:${colIdx}`;
      autoEditKey.value = key;
      stagedEdits[key] = nextVal;
      await commitAllChanges();
      return;
    }
    const colName = rowsPage.value.columns[colIdx];
    const where = rowWhereKey(rowsPage.value.rows[rowIdx]);
    saving.value = true;
    error.value = null;
    try {
      await api.mutateTable(props.connectionId, props.tableName, {
        database: props.database,
        inserts: [],
        updates: [{ where, values: { [colName]: nextVal } }],
        deletes: [],
      });
      await loadData();
      statusMessage.value = "Updated 1 cell";
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err);
    } finally {
      saving.value = false;
    }
  } else {
    stagedEdits[`${rowIdx}:${colIdx}`] = nextVal;
  }
}

async function commitCellEdit() {
  if (!editingCell.value || !rowsPage.value) return;
  const { rowIdx, colIdx } = editingCell.value;
  const original = rowsPage.value.rows[rowIdx]?.[colIdx];
  const nextVal: unknown = editingValue.value === "" && original === null ? null : editingValue.value;
  editingCell.value = null;
  await applyCellValue(rowIdx, colIdx, nextVal);
}

const gridMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  colName: string | null;
  rowIdx: number | null;
  colIdx: number | null;
  cellValue: unknown;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, colName: null, rowIdx: null, colIdx: null, cellValue: null, items: [] });

function openHeaderMenu(ev: MouseEvent, colName: string) {
  gridMenu.colName = colName;
  gridMenu.rowIdx = null;
  gridMenu.colIdx = null;
  gridMenu.cellValue = null;
  gridMenu.x = ev.clientX;
  gridMenu.y = ev.clientY;
  gridMenu.items = [
    { id: "sort-asc", label: "Sort Ascending", icon: "filter" },
    { id: "sort-desc", label: "Sort Descending", icon: "filter" },
    { id: "clear-sort", label: "Clear Sort", disabled: !orderBy.value },
    { id: "div-col", label: "", divider: true },
    { id: "copy-col", label: "Copy Column Name", icon: "copy" },
  ];
  gridMenu.open = true;
}

function openCellMenu(ev: MouseEvent, rIdx: number, cIdx: number, cell: unknown) {
  selectedRowIndex.value = rIdx;
  const colName = rowsPage.value?.columns[cIdx] ?? "";
  const displayed = cellDisplayValue(rIdx, cIdx, cell);
  gridMenu.colName = colName;
  gridMenu.rowIdx = rIdx;
  gridMenu.colIdx = cIdx;
  gridMenu.cellValue = displayed;
  gridMenu.x = ev.clientX;
  gridMenu.y = ev.clientY;
  const isDeleted = deletedRowIndices.value.has(rIdx);
  gridMenu.items = [
    { id: "edit-cell", label: "Edit Cell", icon: "edit" },
    { id: "set-null", label: "Set Cell to NULL", disabled: displayed === null || displayed === undefined },
    { id: "div-copy", label: "", divider: true },
    { id: "copy-cell", label: "Copy Cell Value", icon: "copy" },
    { id: "copy-row-json", label: "Copy Row as JSON", icon: "copy" },
    { id: "copy-row-csv", label: "Copy Row as CSV", icon: "copy" },
    { id: "copy-row-sql", label: "Copy Row as SQL INSERT", icon: "copy" },
    { id: "div-flt", label: "", divider: true },
    { id: "filter-val", label: "Filter by This Value", icon: "filter" },
    { id: "clear-filter", label: "Clear Filter", disabled: !whereClause.value },
    { id: "div-row", label: "", divider: true },
    { id: "add-row", label: "Add New Row", icon: "plus" },
    { id: "toggle-delete", label: isDeleted ? "Undo Row Deletion" : "Mark Row for Deletion", icon: "trash", danger: !isDeleted },
    { id: "refresh", label: "Refresh Table Data", icon: "refresh" },
  ];
  gridMenu.open = true;
}

function openGridPanelMenu(ev: MouseEvent) {
  gridMenu.colName = null;
  gridMenu.rowIdx = null;
  gridMenu.colIdx = null;
  gridMenu.cellValue = null;
  gridMenu.x = ev.clientX;
  gridMenu.y = ev.clientY;
  gridMenu.items = [
    { id: "add-row", label: "Add New Row", icon: "plus" },
    { id: "refresh", label: "Refresh Table Data", icon: "refresh" },
    { id: "clear-filter", label: "Clear Filter", disabled: !whereClause.value },
  ];
  gridMenu.open = true;
}

async function onSelectGridMenu(id: string) {
  const cols = rowsPage.value?.columns ?? [];
  const rIdx = gridMenu.rowIdx;
  const cIdx = gridMenu.colIdx;
  const row = rIdx !== null ? rowsPage.value?.rows[rIdx] : undefined;

  if (id === "sort-asc" && gridMenu.colName) {
    orderBy.value = `${quoteIdent(gridMenu.colName, props.driver ?? "sqlite")} ASC`;
    pageIndex.value = 0;
    await loadData();
  } else if (id === "sort-desc" && gridMenu.colName) {
    orderBy.value = `${quoteIdent(gridMenu.colName, props.driver ?? "sqlite")} DESC`;
    pageIndex.value = 0;
    await loadData();
  } else if (id === "clear-sort") {
    orderBy.value = "";
    pageIndex.value = 0;
    await loadData();
  } else if (id === "copy-col" && gridMenu.colName) {
    await navigator.clipboard?.writeText(gridMenu.colName).catch(() => undefined);
  } else if (id === "edit-cell" && rIdx !== null && cIdx !== null) {
    startEditCell(rIdx, cIdx, gridMenu.cellValue);
  } else if (id === "set-null" && rIdx !== null && cIdx !== null) {
    await applyCellValue(rIdx, cIdx, null);
  } else if (id === "copy-cell") {
    await navigator.clipboard?.writeText(formatCellText(gridMenu.cellValue)).catch(() => undefined);
  } else if (id === "copy-row-json" && row) {
    await navigator.clipboard?.writeText(formatRowAsJson(cols, row)).catch(() => undefined);
  } else if (id === "copy-row-csv" && row) {
    await navigator.clipboard?.writeText(formatRowAsCsv(cols, row)).catch(() => undefined);
  } else if (id === "copy-row-sql" && row) {
    await navigator.clipboard?.writeText(formatRowAsSqlInsert(props.tableName, cols, row)).catch(() => undefined);
  } else if (id === "filter-val" && gridMenu.colName) {
    const qCol = quoteIdent(gridMenu.colName, props.driver ?? "sqlite");
    whereClause.value =
      gridMenu.cellValue === null || gridMenu.cellValue === undefined
        ? `${qCol} IS NULL`
        : `${qCol} = ${sqlLiteral(gridMenu.cellValue)}`;
    pageIndex.value = 0;
    await loadData();
  } else if (id === "clear-filter") {
    whereClause.value = "";
    pageIndex.value = 0;
    await loadData();
  } else if (id === "add-row") {
    addEmptyRow();
  } else if (id === "toggle-delete" && rIdx !== null) {
    selectedRowIndex.value = rIdx;
    toggleDeleteSelectedRow();
  } else if (id === "refresh") {
    await loadData();
  }
}

function addEmptyRow() {
  if (!rowsPage.value) return;
  const rowObj: Record<string, unknown> = {};
  for (const col of rowsPage.value.columns) rowObj[col] = "";
  insertedRows.value.push(rowObj);
  if (txMode.value === "auto") txMode.value = "manual";
}

function toggleDeleteSelectedRow() {
  if (selectedRowIndex.value === null) return;
  const next = new Set(deletedRowIndices.value);
  if (next.has(selectedRowIndex.value)) next.delete(selectedRowIndex.value);
  else next.add(selectedRowIndex.value);
  deletedRowIndices.value = next;
  if (txMode.value === "auto") txMode.value = "manual";
}

async function commitAllChanges(confirmedAllowDestructive = false, skipProdPrompt = false) {
  if (!rowsPage.value || pendingCount.value === 0) return;
  if (!skipProdPrompt && props.environment === "prod") {
    const hasDeletes = deletedRowIndices.value.size > 0;
    const summaryLines = [
      `Target: ${props.database ? `${props.database}.` : ""}${props.tableName}`,
      `Inserts: ${insertedRows.value.length}`,
      `Updates: ${Object.keys(stagedEdits).length}`,
      `Deletes: ${deletedRowIndices.value.size}`,
    ];
    prodConfirm.value = {
      open: true,
      sql: summaryLines.join("\n"),
      risk: hasDeletes ? "destructive" : "write",
    };
    return;
  }
  saving.value = true;
  error.value = null;
  statusMessage.value = null;
  try {
    const updatesMap = new Map<number, Record<string, unknown>>();
    for (const [key, val] of Object.entries(stagedEdits)) {
      const [rStr, cStr] = key.split(":");
      const rIdx = Number(rStr);
      const cIdx = Number(cStr);
      const colName = rowsPage.value.columns[cIdx];
      if (!updatesMap.has(rIdx)) updatesMap.set(rIdx, {});
      updatesMap.get(rIdx)![colName] = val;
    }

    const updates: TableRowUpdate[] = [];
    for (const [rIdx, values] of updatesMap.entries()) {
      updates.push({
        where: rowWhereKey(rowsPage.value.rows[rIdx]),
        values,
      });
    }

    const deletes: Array<Record<string, unknown>> = [];
    for (const rIdx of deletedRowIndices.value) {
      deletes.push(rowWhereKey(rowsPage.value.rows[rIdx]));
    }

    const res = await api.mutateTable(props.connectionId, props.tableName, {
      database: props.database,
      allowDestructive: confirmedAllowDestructive,
      inserts: insertedRows.value,
      updates,
      deletes,
    });
    await loadData();
    statusMessage.value = `Committed: +${res.inserted} inserted, ~${res.updated} updated, -${res.deleted} deleted`;
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    saving.value = false;
  }
}

watch(
  () => [props.connectionId, props.database, props.tableName, pageIndex.value],
  () => {
    void loadData();
  },
);

onMounted(() => {
  void loadData();
});
</script>

<template>
  <div class="flex flex-col h-full min-h-0 text-xs">
    <!-- Top Mode + Actions Bar -->
    <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b dbn-border dbn-panel">
      <div class="flex items-center gap-1.5">
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'data' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'data'"
        >
          <AppIcon name="table" size-class="w-3.5 h-3.5" /> Data
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'columns' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'columns'"
        >
          <AppIcon name="columns" size-class="w-3.5 h-3.5" /> Columns ({{ columns.length }})
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'indexes' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'indexes'"
        >
          <AppIcon name="key" size-class="w-3.5 h-3.5" /> Indexes
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'fks' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'fks'"
        >
          <AppIcon name="link" size-class="w-3.5 h-3.5" /> Foreign Keys
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'triggers' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'triggers'"
        >
          <AppIcon name="play" size-class="w-3.5 h-3.5" /> Triggers
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded inline-flex items-center gap-1"
          :class="viewTab === 'ddl' ? 'dbn-accent-btn' : 'dbn-muted'"
          @click="viewTab = 'ddl'"
        >
          <AppIcon name="file" size-class="w-3.5 h-3.5" /> DDL
        </button>
      </div>

      <div v-if="viewTab === 'data'" class="flex items-center gap-1.5">
        <span
          v-if="environment === 'prod'"
          class="inline-flex items-center gap-1 px-2 py-0.5 rounded border dbn-badge-prod font-semibold text-[11px] uppercase tracking-wider"
          title="Editing PRODUCTION table — commits require confirmation"
        >
          <AppIcon name="shield" size-class="w-3 h-3 dbn-text-danger" /> PROD
        </span>
        <button
          type="button"
          class="px-2 py-1 rounded border dbn-border text-[11px]"
          :class="txMode === 'manual' ? 'dbn-alert-warning' : ''"
          title="Toggle Auto / Manual transaction staging"
          @click="txMode = txMode === 'auto' ? 'manual' : 'auto'"
        >
          Tx: {{ txMode === "auto" ? "Auto" : "Manual" }}
        </button>
        <button
          type="button"
          class="px-2 py-1 rounded border dbn-border inline-flex items-center gap-1"
          @click="addEmptyRow"
        >
          <Plus class="w-3.5 h-3.5" /> Add Row
        </button>
        <button
          type="button"
          class="px-2 py-1 rounded border dbn-border inline-flex items-center gap-1 disabled:opacity-40"
          :disabled="selectedRowIndex === null"
          @click="toggleDeleteSelectedRow"
        >
          <Trash2 class="w-3.5 h-3.5 text-red-400" /> Delete Row
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded dbn-btn-success inline-flex items-center gap-1 disabled:opacity-40"
          :disabled="pendingCount === 0 || saving"
          @click="commitAllChanges()"
        >
          <Check class="w-3.5 h-3.5" /> Commit{{ pendingCount > 0 ? ` (${pendingCount})` : "" }}
        </button>
        <button
          type="button"
          class="px-2 py-1 rounded border dbn-border inline-flex items-center gap-1 disabled:opacity-40"
          :disabled="pendingCount === 0"
          @click="clearStaged"
        >
          <RotateCcw class="w-3.5 h-3.5" /> Rollback
        </button>
        <button
          type="button"
          class="px-2 py-1 rounded border dbn-border inline-flex items-center gap-1"
          :disabled="loading"
          @click="loadData"
        >
          <RefreshCw class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <!-- WHERE / ORDER BY Bar -->
    <div v-if="viewTab === 'data'" class="flex flex-wrap items-center gap-2 px-3 py-1.5 border-b dbn-border dbn-panel">
      <div class="flex items-center gap-1.5 flex-1 min-w-[180px]">
        <span class="font-mono text-[11px] dbn-muted">WHERE</span>
        <input
          v-model="whereClause"
          class="flex-1 rounded border dbn-input px-2 py-0.5 font-mono text-xs"
          placeholder="id > 0 AND status = 'active'"
          @keydown.enter.prevent="pageIndex = 0; loadData()"
        />
      </div>
      <div class="flex items-center gap-1.5 w-full md:w-64">
        <span class="font-mono text-[11px] dbn-muted">ORDER BY</span>
        <input
          v-model="orderBy"
          class="flex-1 rounded border dbn-input px-2 py-0.5 font-mono text-xs"
          placeholder="id DESC"
          @keydown.enter.prevent="pageIndex = 0; loadData()"
        />
      </div>
      <button type="button" class="px-2.5 py-0.5 rounded dbn-elevated border dbn-border" @click="pageIndex = 0; loadData()">
        Apply
      </button>
    </div>

    <div
      v-if="error"
      class="flex items-center justify-between gap-2 border-b dbn-alert-error px-3 py-1.5 flex-shrink-0"
    >
      <span class="truncate">{{ error }}</span>
      <button type="button" aria-label="Dismiss error" class="w-6 h-6 flex items-center justify-center rounded dbn-hover opacity-75 hover:opacity-100" @click="error = null">
        <X class="w-3.5 h-3.5" />
      </button>
    </div>
    <div
      v-else-if="statusMessage"
      class="flex items-center justify-between gap-2 border-b dbn-alert-success px-3 py-1.5 flex-shrink-0"
    >
      <span class="truncate">{{ statusMessage }}</span>
      <button type="button" aria-label="Dismiss status message" class="w-6 h-6 flex items-center justify-center rounded dbn-hover opacity-75 hover:opacity-100" @click="statusMessage = null">
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Data Grid -->
    <template v-if="viewTab === 'data'">
      <div
        tabindex="0"
        class="flex-1 overflow-auto focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
        @keydown="handleGridKeydown"
        @contextmenu.prevent="openGridPanelMenu($event)"
      >
        <table v-if="rowsPage" class="w-full border-collapse">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
            <tr>
              <th class="px-3 py-1.5 text-left dbn-muted border-r dbn-border w-12">#</th>
              <th
                v-for="col in rowsPage.columns"
                :key="col"
                class="px-2.5 py-1 text-left border-r dbn-border whitespace-nowrap"
                @contextmenu.prevent.stop="openHeaderMenu($event, col)"
              >
                <div class="flex items-center gap-1 font-medium">
                  <KeyRound v-if="columnMetaByName[col]?.primaryKey" class="w-3 h-3 dbn-text-warning" />
                  <span>{{ col }}</span>
                </div>
                <div v-if="columnMetaByName[col]" class="text-[11px] font-mono dbn-muted">
                  {{ columnMetaByName[col].dataType }}
                </div>
              </th>
            </tr>
          </thead>
          <tbody>
            <!-- Inserted Rows -->
            <tr
              v-for="(ins, iIdx) in insertedRows"
              :key="`ins-${iIdx}`"
              class="border-b dbn-row-inserted"
            >
              <td class="px-2.5 py-1 font-mono dbn-text-success border-r dbn-border">+{{ iIdx + 1 }}</td>
              <td v-for="col in rowsPage.columns" :key="col" class="px-1.5 py-0.5 border-r dbn-border">
                <input
                  v-model="ins[col]"
                  class="w-full dbn-input border border-emerald-500/50 rounded px-1.5 py-0.5 font-mono text-xs"
                />
              </td>
            </tr>

            <!-- Existing Rows -->
            <tr
              v-for="(row, rIdx) in rowsPage.rows"
              :key="rIdx"
              :ref="(el) => setRowRef(rIdx, el)"
              class="border-b dbn-border cursor-pointer scroll-mt-12"
              :class="[
                selectedRowIndex === rIdx ? 'dbn-accent-active' : 'hover:opacity-90',
                deletedRowIndices.has(rIdx) ? 'bg-rose-500/15 line-through opacity-70' : '',
              ]"
              @click="selectedRowIndex = rIdx"
            >
              <td class="px-2.5 py-1 font-mono dbn-muted border-r dbn-border">
                {{ pageIndex * pageSize + rIdx + 1 }}
              </td>
              <td
                v-for="(cell, cIdx) in row"
                :key="cIdx"
                class="px-2.5 py-1 font-mono border-r dbn-border max-w-[300px] truncate"
                :class="[
                  cellDisplayValue(rIdx, cIdx, cell) === null || cellDisplayValue(rIdx, cIdx, cell) === undefined
                    ? 'dbn-muted italic'
                    : '',
                  isCellEdited(rIdx, cIdx) ? 'bg-amber-500/20 dbn-text-warning' : '',
                ]"
                @dblclick="startEditCell(rIdx, cIdx, cellDisplayValue(rIdx, cIdx, cell))"
                @contextmenu.prevent.stop="openCellMenu($event, rIdx, cIdx, cell)"
              >
                <input
                  v-if="editingCell?.rowIdx === rIdx && editingCell?.colIdx === cIdx"
                  v-model="editingValue"
                  autofocus
                  class="w-full dbn-input border rounded px-1 py-0.5 font-mono text-xs"
                  @blur="commitCellEdit"
                  @keydown.enter.prevent="commitCellEdit"
                  @keydown.escape.prevent="editingCell = null"
                />
                <span v-else>
                  {{
                    cellDisplayValue(rIdx, cIdx, cell) === null || cellDisplayValue(rIdx, cIdx, cell) === undefined
                      ? "NULL"
                      : cellDisplayValue(rIdx, cIdx, cell)
                  }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="rowsPage" class="flex items-center justify-between px-4 py-2 border-t dbn-border dbn-muted">
        <span>{{ rowsPage.totalRows }} total rows (double-click any cell to edit)</span>
        <div class="flex items-center gap-2">
          <button
            type="button"
            class="p-1 rounded border dbn-border disabled:opacity-40"
            :disabled="pageIndex <= 0"
            @click="pageIndex--"
          >
            <ChevronLeft class="w-3.5 h-3.5" />
          </button>
          <span>Page {{ pageIndex + 1 }} / {{ totalPages }}</span>
          <button
            type="button"
            class="p-1 rounded border dbn-border disabled:opacity-40"
            :disabled="pageIndex + 1 >= totalPages"
            @click="pageIndex++"
          >
            <ChevronRight class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </template>

    <TableDetailsTab
      v-else
      :connection-id="connectionId"
      :connection-name="connectionName"
      :environment="environment"
      :database="database"
      :table-name="tableName"
      :initial-sub-tab="viewTab"
      hide-header
      class="flex-1 min-h-0"
      @altered="loadData()"
    />

    <ProdConfirmDialog
      :open="prodConfirm.open"
      :connection-name="connectionName || 'Production'"
      :database="database"
      :sql="prodConfirm.sql"
      :risk="prodConfirm.risk"
      @cancel="
        () => {
          prodConfirm.open = false;
          if (autoEditKey) {
            delete stagedEdits[autoEditKey];
            autoEditKey = null;
          }
        }
      "
      @confirm="
        () => {
          prodConfirm.open = false;
          autoEditKey = null;
          void commitAllChanges(true, true);
        }
      "
    />

    <AppContextMenu
      :open="gridMenu.open"
      :x="gridMenu.x"
      :y="gridMenu.y"
      :items="gridMenu.items"
      @close="gridMenu.open = false"
      @select="onSelectGridMenu"
    />
  </div>
</template>
