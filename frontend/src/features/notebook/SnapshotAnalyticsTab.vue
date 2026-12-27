<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import {
  ArrowDown,
  ArrowUp,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Download,
  Filter,
  GitCompare,
  Layers,
  Plus,
  Search,
  Sigma,
  Table2,
  Trash2,
} from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import SnapshotChartView from "@/features/notebook/SnapshotChartView.vue";
import SnapshotCompareView from "@/features/notebook/SnapshotCompareView.vue";
import SnapshotGroupView from "@/features/notebook/SnapshotGroupView.vue";
import { api, type NotebookSnapshot } from "@/lib/api";
import { formatCellText, formatRowAsCsv, formatRowAsJson } from "@/lib/rowCopyUtils";

const props = defineProps<{
  snapshotId: string;
  initialSubTab?: "data" | "group" | "chart" | "compare" | "stats";
}>();

const snapshot = ref<NotebookSnapshot | null>(null);
const loading = ref(false);
const loadError = ref<string | null>(null);
const subTab = ref<"data" | "group" | "chart" | "compare" | "stats">(props.initialSubTab ?? "data");

watch(() => props.initialSubTab, (t) => {
  if (t) subTab.value = t;
});

// Filtering & sorting
type FilterOp = "contains" | "eq" | "neq" | "gt" | "lt" | "gte" | "lte" | "empty" | "not_empty";
interface FilterRule {
  id: string;
  column: string;
  op: FilterOp;
  value: string;
}

const globalSearch = ref("");
const filters = ref<FilterRule[]>([]);
const sortCol = ref<string | null>(null);
const sortDir = ref<"asc" | "desc">("asc");
const pageIndex = ref(0);
const pageSize = ref(50);

async function loadSnapshot() {
  loading.value = true;
  loadError.value = null;
  try {
    snapshot.value = await api.loadSnapshotRaw(props.snapshotId);
  } catch (err) {
    snapshot.value = null;
    loadError.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadSnapshot();
});

watch(
  () => props.snapshotId,
  () => {
    pageIndex.value = 0;
    filters.value = [];
    void loadSnapshot();
  },
);

const colOptions = computed<SelectOption<string>[]>(() =>
  (snapshot.value?.columns ?? []).map((c) => ({ value: c, label: c })),
);

const opOptions: SelectOption<string>[] = [
  { value: "contains", label: "contains" },
  { value: "eq", label: "=" },
  { value: "neq", label: "!=" },
  { value: "gt", label: ">" },
  { value: "lt", label: "<" },
  { value: "gte", label: ">=" },
  { value: "lte", label: "<=" },
  { value: "empty", label: "is empty" },
  { value: "not_empty", label: "not empty" },
];

function addFilter() {
  const firstCol = snapshot.value?.columns[0];
  if (!firstCol) return;
  filters.value.push({ id: crypto.randomUUID(), column: firstCol, op: "contains", value: "" });
}

function removeFilter(id: string) {
  filters.value = filters.value.filter((f) => f.id !== id);
}

function matchesRule(cell: unknown, rule: FilterRule): boolean {
  const isEmpty = cell === null || cell === undefined || String(cell).trim() === "";
  if (rule.op === "empty") return isEmpty;
  if (rule.op === "not_empty") return !isEmpty;
  const strCell = isEmpty ? "" : String(cell);
  const needle = rule.value;
  if (rule.op === "contains") return strCell.toLowerCase().includes(needle.toLowerCase());
  if (rule.op === "eq") return strCell.toLowerCase() === needle.toLowerCase();
  if (rule.op === "neq") return strCell.toLowerCase() !== needle.toLowerCase();
  if (!isEmpty && needle.trim() !== "") {
    const numCell = Number(cell);
    const numNeedle = Number(needle);
    if (Number.isFinite(numCell) && Number.isFinite(numNeedle)) {
      if (rule.op === "gt") return numCell > numNeedle;
      if (rule.op === "lt") return numCell < numNeedle;
      if (rule.op === "gte") return numCell >= numNeedle;
      if (rule.op === "lte") return numCell <= numNeedle;
    }
  }
  if (rule.op === "gt") return strCell > needle;
  if (rule.op === "lt") return strCell < needle;
  if (rule.op === "gte") return strCell >= needle;
  if (rule.op === "lte") return strCell <= needle;
  return true;
}

const filteredRows = computed(() => {
  if (!snapshot.value) return [];
  const cols = snapshot.value.columns;
  const q = globalSearch.value.trim().toLowerCase();
  let rows = snapshot.value.rows.filter((row) => {
    if (q && !row.some((c) => c !== null && c !== undefined && String(c).toLowerCase().includes(q))) {
      return false;
    }
    for (const rule of filters.value) {
      const idx = cols.indexOf(rule.column);
      if (idx >= 0 && !matchesRule(row[idx], rule)) return false;
    }
    return true;
  });

  if (sortCol.value) {
    const sIdx = cols.indexOf(sortCol.value);
    if (sIdx >= 0) {
      rows = [...rows].sort((a, b) => {
        const av = a[sIdx];
        const bv = b[sIdx];
        const an = Number(av);
        const bn = Number(bv);
        let cmp = 0;
        if (av !== null && bv !== null && av !== "" && bv !== "" && Number.isFinite(an) && Number.isFinite(bn)) {
          cmp = an - bn;
        } else {
          cmp = String(av ?? "").localeCompare(String(bv ?? ""));
        }
        return sortDir.value === "asc" ? cmp : -cmp;
      });
    }
  }
  return rows;
});

const totalPages = computed(() => Math.max(1, Math.ceil(filteredRows.value.length / pageSize.value)));
watch(totalPages, (tp) => {
  if (pageIndex.value >= tp) pageIndex.value = 0;
});
const pagedRows = computed(() => {
  const start = pageIndex.value * pageSize.value;
  return filteredRows.value.slice(start, start + pageSize.value);
});

function toggleSort(col: string) {
  if (sortCol.value === col) {
    sortDir.value = sortDir.value === "asc" ? "desc" : "asc";
  } else {
    sortCol.value = col;
    sortDir.value = "asc";
  }
}

const snapMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  colName: string | null;
  row: unknown[] | null;
  cellValue: unknown;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, colName: null, row: null, cellValue: null, items: [] });

function openSnapHeaderMenu(ev: MouseEvent, col: string) {
  snapMenu.colName = col;
  snapMenu.row = null;
  snapMenu.cellValue = null;
  snapMenu.x = ev.clientX;
  snapMenu.y = ev.clientY;
  snapMenu.items = [
    { id: "sort-asc", label: "Sort Ascending", icon: "filter" },
    { id: "sort-desc", label: "Sort Descending", icon: "filter" },
    { id: "clear-sort", label: "Clear Sort", disabled: !sortCol.value },
    { id: "div", label: "", divider: true },
    { id: "copy-col", label: "Copy Column Name", icon: "copy" },
  ];
  snapMenu.open = true;
}

function openSnapCellMenu(ev: MouseEvent, row: unknown[], cIdx: number, cell: unknown) {
  const col = snapshot.value?.columns[cIdx] ?? "";
  snapMenu.colName = col;
  snapMenu.row = row;
  snapMenu.cellValue = cell;
  snapMenu.x = ev.clientX;
  snapMenu.y = ev.clientY;
  const hasFilters = filters.value.length > 0 || globalSearch.value.trim().length > 0;
  snapMenu.items = [
    { id: "copy-cell", label: "Copy Cell Value", icon: "copy" },
    { id: "copy-row-json", label: "Copy Row as JSON", icon: "copy" },
    { id: "copy-row-csv", label: "Copy Row as CSV", icon: "copy" },
    { id: "div-flt", label: "", divider: true },
    { id: "filter-val", label: "Filter by This Value", icon: "filter" },
    { id: "clear-filters", label: "Clear All Filters", disabled: !hasFilters },
    { id: "div-exp", label: "", divider: true },
    { id: "export-csv", label: "Export Filtered CSV", icon: "download" },
  ];
  snapMenu.open = true;
}

function openSnapPanelMenu(ev: MouseEvent) {
  if (!snapshot.value) return;
  snapMenu.colName = null;
  snapMenu.row = null;
  snapMenu.cellValue = null;
  snapMenu.x = ev.clientX;
  snapMenu.y = ev.clientY;
  const hasFilters = filters.value.length > 0 || globalSearch.value.trim().length > 0;
  snapMenu.items = [
    { id: "add-filter", label: "Add Column Filter", icon: "filter" },
    { id: "clear-filters", label: "Clear All Filters", disabled: !hasFilters },
    { id: "export-csv", label: "Export Filtered CSV", icon: "download" },
    { id: "div", label: "", divider: true },
    { id: "refresh", label: "Refresh Snapshot", icon: "refresh" },
  ];
  snapMenu.open = true;
}

async function onSelectSnapMenu(id: string) {
  const snap = snapshot.value;
  if (id === "sort-asc" && snapMenu.colName) {
    sortCol.value = snapMenu.colName;
    sortDir.value = "asc";
  } else if (id === "sort-desc" && snapMenu.colName) {
    sortCol.value = snapMenu.colName;
    sortDir.value = "desc";
  } else if (id === "clear-sort") {
    sortCol.value = null;
  } else if (id === "copy-col" && snapMenu.colName) {
    await navigator.clipboard?.writeText(snapMenu.colName).catch(() => undefined);
  } else if (id === "copy-cell") {
    await navigator.clipboard?.writeText(formatCellText(snapMenu.cellValue)).catch(() => undefined);
  } else if (id === "copy-row-json" && snapMenu.row && snap) {
    await navigator.clipboard?.writeText(formatRowAsJson(snap.columns, snapMenu.row)).catch(() => undefined);
  } else if (id === "copy-row-csv" && snapMenu.row && snap) {
    await navigator.clipboard?.writeText(formatRowAsCsv(snap.columns, snapMenu.row)).catch(() => undefined);
  } else if (id === "filter-val" && snapMenu.colName) {
    const isEmpty = snapMenu.cellValue === null || snapMenu.cellValue === undefined || String(snapMenu.cellValue).trim() === "";
    filters.value.push({
      id: crypto.randomUUID(),
      column: snapMenu.colName,
      op: isEmpty ? "empty" : "eq",
      value: isEmpty ? "" : String(snapMenu.cellValue),
    });
    pageIndex.value = 0;
  } else if (id === "add-filter") {
    addFilter();
  } else if (id === "clear-filters") {
    filters.value = [];
    globalSearch.value = "";
    pageIndex.value = 0;
  } else if (id === "export-csv" && snap) {
    exportCsv(snap.columns, filteredRows.value, `snapshot-filtered-${snap.id}.csv`);
  } else if (id === "refresh") {
    await loadSnapshot();
  }
}

// Column statistics
const columnStats = computed(() => {
  if (!snapshot.value) return [];
  return snapshot.value.columns.map((col, idx) => {
    let nonNull = 0;
    let nulls = 0;
    const distinct = new Set<string>();
    const nums: number[] = [];
    for (const r of filteredRows.value) {
      const v = r[idx];
      if (v === null || v === undefined || String(v).trim() === "") {
        nulls++;
      } else {
        nonNull++;
        distinct.add(String(v));
        const n = Number(v);
        if (Number.isFinite(n)) nums.push(n);
      }
    }
    const isNumeric = nums.length > 0 && nums.length === nonNull;
    let minVal = 0;
    let maxVal = 0;
    let sumVal = 0;
    if (isNumeric) {
      minVal = nums[0];
      maxVal = nums[0];
      for (const n of nums) {
        if (n < minVal) minVal = n;
        if (n > maxVal) maxVal = n;
        sumVal += n;
      }
    }
    return {
      name: col,
      nonNull,
      nulls,
      distinct: distinct.size,
      min: isNumeric ? minVal : "-",
      max: isNumeric ? maxVal : "-",
      sum: isNumeric ? Number(sumVal.toFixed(4)) : "-",
      avg: isNumeric ? Number((sumVal / nums.length).toFixed(4)) : "-",
    };
  });
});

function exportCsv(cols: string[], rows: unknown[][], filename: string) {
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [cols.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
</script>

<template>
  <div class="flex flex-col h-full w-full overflow-hidden p-3 gap-3 text-xs">
    <div v-if="loading" class="p-6 text-center dbn-muted">Loading snapshot...</div>
    <div v-else-if="loadError" class="p-6 text-center dbn-text-danger">{{ loadError }}</div>
    <div v-else-if="!snapshot" class="p-6 text-center dbn-muted">Snapshot not found.</div>

    <template v-else>
      <!-- Top Bar -->
      <div class="flex items-center justify-between flex-wrap gap-2 pb-2 border-b dbn-border flex-shrink-0">
        <div class="flex items-center gap-1">
          <button
            type="button"
            class="px-2.5 py-1.5 rounded-md border flex items-center gap-1.5 font-medium"
            :class="subTab === 'data' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
            @click="subTab = 'data'"
          >
            <Table2 class="w-3.5 h-3.5" /> Data &amp; Filter ({{ filteredRows.length }})
          </button>
          <button
            type="button"
            class="px-2.5 py-1.5 rounded-md border flex items-center gap-1.5 font-medium"
            :class="subTab === 'group' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
            @click="subTab = 'group'"
          >
            <Layers class="w-3.5 h-3.5" /> Group &amp; Aggregate
          </button>
          <button
            type="button"
            class="px-2.5 py-1.5 rounded-md border flex items-center gap-1.5 font-medium"
            :class="subTab === 'chart' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
            @click="subTab = 'chart'"
          >
            <BarChart3 class="w-3.5 h-3.5" /> Charts
          </button>
          <button
            type="button"
            class="px-2.5 py-1.5 rounded-md border flex items-center gap-1.5 font-medium"
            :class="subTab === 'compare' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
            @click="subTab = 'compare'"
          >
            <GitCompare class="w-3.5 h-3.5" /> Compare
          </button>
          <button
            type="button"
            class="px-2.5 py-1.5 rounded-md border flex items-center gap-1.5 font-medium"
            :class="subTab === 'stats' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
            @click="subTab = 'stats'"
          >
            <Sigma class="w-3.5 h-3.5" /> Column Stats
          </button>
        </div>

        <div v-if="subTab !== 'group'" class="flex items-center gap-2">
          <button
            type="button"
            class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1"
            @click="exportCsv(snapshot.columns, filteredRows, `snapshot-filtered-${snapshot.id}.csv`)"
          >
            <Download class="w-3.5 h-3.5" /> Export CSV
          </button>
        </div>
      </div>

      <!-- Filter Bar (applies to Data, Group, Chart, Stats) -->
      <div v-if="subTab !== 'compare'" class="space-y-2 flex-shrink-0">
        <div class="flex items-center gap-2 flex-wrap">
          <div class="relative w-64">
            <Search class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
            <input
              v-model="globalSearch"
              class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
              placeholder="Quick search all columns..."
              @input="pageIndex = 0"
            />
          </div>
          <button
            type="button"
            class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1"
            @click="addFilter"
          >
            <Filter class="w-3 h-3" /> <Plus class="w-3 h-3" /> Add Column Filter
          </button>
          <span class="text-[11px] dbn-muted">
            Showing {{ filteredRows.length.toLocaleString() }} of {{ snapshot.rows.length.toLocaleString() }} rows
          </span>
        </div>

        <div v-if="filters.length > 0" class="flex flex-wrap gap-2">
          <div
            v-for="rule in filters"
            :key="rule.id"
            class="flex items-center gap-1.5 p-1.5 rounded border dbn-border dbn-elevated"
          >
            <div class="w-36"><AppSelect v-model="rule.column" :options="colOptions" /></div>
            <div class="w-28"><AppSelect v-model="rule.op" :options="opOptions" /></div>
            <input
              v-if="rule.op !== 'empty' && rule.op !== 'not_empty'"
              v-model="rule.value"
              aria-label="Filter value"
              class="w-32 rounded border dbn-input px-2 py-1 text-xs"
              placeholder="Value..."
              @input="pageIndex = 0"
            />
            <button type="button" aria-label="Remove filter" class="w-6 h-6 flex items-center justify-center dbn-muted hover:text-[var(--dbn-danger)]" @click="removeFilter(rule.id)">
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <!-- Sub-tab: Data -->
      <div v-if="subTab === 'data'" class="flex-1 flex flex-col overflow-hidden gap-2" @contextmenu.prevent="openSnapPanelMenu($event)">
        <div class="flex-1 overflow-auto rounded-lg border dbn-border">
          <table class="w-full text-left border-collapse font-mono text-[11px]">
            <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
              <tr>
                <th class="px-2.5 py-1.5 dbn-muted">#</th>
                <th
                  v-for="col in snapshot.columns"
                  :key="col"
                  class="px-2.5 py-1.5 whitespace-nowrap cursor-pointer hover:opacity-80"
                  @click="toggleSort(col)"
                  @contextmenu.prevent.stop="openSnapHeaderMenu($event, col)"
                >
                  <span class="inline-flex items-center gap-1">
                    <span>{{ col }}</span>
                    <ArrowUp v-if="sortCol === col && sortDir === 'asc'" class="w-3 h-3" />
                    <ArrowDown v-else-if="sortCol === col && sortDir === 'desc'" class="w-3 h-3" />
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, rIdx) in pagedRows" :key="rIdx" class="border-b dbn-border last:border-b-0">
                <td class="px-2.5 py-1 dbn-muted">{{ pageIndex * pageSize + rIdx + 1 }}</td>
                <td
                  v-for="(cell, cIdx) in row"
                  :key="cIdx"
                  class="px-2.5 py-1 max-w-[260px] truncate"
                  @contextmenu.prevent.stop="openSnapCellMenu($event, row, cIdx, cell)"
                >
                  {{ cell === null || cell === undefined ? "NULL" : String(cell) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="flex items-center justify-between flex-shrink-0 text-[11px] dbn-muted">
          <span>Page {{ pageIndex + 1 }} of {{ totalPages }}</span>
          <div class="flex items-center gap-1">
            <button
              type="button"
              :disabled="pageIndex === 0"
              class="p-1 rounded border dbn-border disabled:opacity-35"
              @click="pageIndex--"
            >
              <ChevronLeft class="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              :disabled="pageIndex + 1 >= totalPages"
              class="p-1 rounded border dbn-border disabled:opacity-35"
              @click="pageIndex++"
            >
              <ChevronRight class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      <!-- Sub-tab: Group & Aggregate -->
      <div v-else-if="subTab === 'group'" class="flex-1 overflow-hidden">
        <SnapshotGroupView
          :columns="snapshot.columns"
          :rows="filteredRows"
          :snapshot-id="snapshot.id"
        />
      </div>

      <!-- Sub-tab: Charts -->
      <div v-else-if="subTab === 'chart'" class="flex-1 overflow-hidden">
        <SnapshotChartView :columns="snapshot.columns" :rows="filteredRows" />
      </div>

      <!-- Sub-tab: Compare -->
      <div v-else-if="subTab === 'compare'" class="flex-1 overflow-hidden">
        <SnapshotCompareView :base-snapshot="snapshot" />
      </div>

      <!-- Sub-tab: Column Stats -->
      <div v-else class="flex-1 overflow-auto rounded-lg border dbn-border">
        <table class="w-full text-left border-collapse font-mono text-[11px]">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
            <tr>
              <th class="px-3 py-2">Column</th>
              <th class="px-3 py-2">Non-Null</th>
              <th class="px-3 py-2">Nulls</th>
              <th class="px-3 py-2">Distinct</th>
              <th class="px-3 py-2">Min</th>
              <th class="px-3 py-2">Max</th>
              <th class="px-3 py-2">Sum</th>
              <th class="px-3 py-2">Avg</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="st in columnStats" :key="st.name" class="border-b dbn-border last:border-b-0">
              <td class="px-3 py-1.5 font-semibold">{{ st.name }}</td>
              <td class="px-3 py-1.5">{{ st.nonNull }}</td>
              <td class="px-3 py-1.5">{{ st.nulls }}</td>
              <td class="px-3 py-1.5">{{ st.distinct }}</td>
              <td class="px-3 py-1.5">{{ st.min }}</td>
              <td class="px-3 py-1.5">{{ st.max }}</td>
              <td class="px-3 py-1.5">{{ st.sum }}</td>
              <td class="px-3 py-1.5">{{ st.avg }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <AppContextMenu
      :open="snapMenu.open"
      :x="snapMenu.x"
      :y="snapMenu.y"
      :items="snapMenu.items"
      @close="snapMenu.open = false"
      @select="onSelectSnapMenu"
    />
  </div>
</template>
