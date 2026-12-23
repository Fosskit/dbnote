<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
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
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import SnapshotChartView from "@/features/notebook/SnapshotChartView.vue";
import SnapshotCompareView from "@/features/notebook/SnapshotCompareView.vue";
import SnapshotGroupView from "@/features/notebook/SnapshotGroupView.vue";
import { api, type NotebookSnapshot } from "@/lib/api";

const props = defineProps<{
  snapshotId: string;
  initialSubTab?: "data" | "group" | "chart" | "compare" | "stats";
}>();

const snapshot = ref<NotebookSnapshot | null>(null);
const loading = ref(false);
const subTab = ref<"data" | "group" | "chart" | "compare" | "stats">(props.initialSubTab ?? "data");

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

// Grouping
const groupByCol = ref("");
const groupByCol2 = ref("");
const aggMetricCol = ref("");
const aggOp = ref<"count" | "sum" | "avg" | "min" | "max" | "distinct">("count");

async function loadSnapshot() {
  loading.value = true;
  try {
    const res = await api.loadSnapshotRaw(props.snapshotId);
    snapshot.value = res;
    if (res && res.columns.length > 0) {
      groupByCol.value = res.columns[0];
      aggMetricCol.value = res.columns[1] ?? res.columns[0];
    }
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

const optionalColOptions = computed<SelectOption<string>[]>(() => [
  { value: "", label: "(None)" },
  ...colOptions.value,
]);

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

const aggOpOptions: SelectOption<string>[] = [
  { value: "count", label: "COUNT(*)" },
  { value: "sum", label: "SUM" },
  { value: "avg", label: "AVG" },
  { value: "min", label: "MIN" },
  { value: "max", label: "MAX" },
  { value: "distinct", label: "COUNT DISTINCT" },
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
  const numCell = Number(cell);
  const numNeedle = Number(needle);
  if (Number.isFinite(numCell) && Number.isFinite(numNeedle) && needle.trim() !== "") {
    if (rule.op === "gt") return numCell > numNeedle;
    if (rule.op === "lt") return numCell < numNeedle;
    if (rule.op === "gte") return numCell >= numNeedle;
    if (rule.op === "lte") return numCell <= numNeedle;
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

// Grouping computation
const groupedResult = computed(() => {
  if (!snapshot.value || !groupByCol.value) return { columns: [] as string[], rows: [] as unknown[][] };
  const cols = snapshot.value.columns;
  const g1 = cols.indexOf(groupByCol.value);
  const g2 = groupByCol2.value ? cols.indexOf(groupByCol2.value) : -1;
  const mIdx = cols.indexOf(aggMetricCol.value);
  if (g1 < 0) return { columns: [], rows: [] };

  const buckets = new Map<string, { keys: string[]; vals: unknown[] }>();
  for (const row of filteredRows.value) {
    const k1 = row[g1] === null || row[g1] === undefined ? "(null)" : String(row[g1]);
    const k2 = g2 >= 0 ? (row[g2] === null || row[g2] === undefined ? "(null)" : String(row[g2])) : null;
    const key = k2 !== null ? `${k1}\u0000${k2}` : k1;
    if (!buckets.has(key)) {
      buckets.set(key, { keys: k2 !== null ? [k1, k2] : [k1], vals: [] });
    }
    if (mIdx >= 0) buckets.get(key)!.vals.push(row[mIdx]);
  }

  const metricLabel = aggOp.value === "count" ? "count" : `${aggOp.value}(${aggMetricCol.value})`;
  const outCols = g2 >= 0 ? [groupByCol.value, groupByCol2.value, metricLabel] : [groupByCol.value, metricLabel];
  const outRows: unknown[][] = [];

  for (const entry of buckets.values()) {
    let aggVal: number | string = entry.vals.length;
    if (aggOp.value === "distinct") {
      aggVal = new Set(entry.vals.map((v) => String(v ?? ""))).size;
    } else if (aggOp.value !== "count") {
      const nums = entry.vals.map((v) => Number(v)).filter((n) => Number.isFinite(n));
      if (nums.length === 0) aggVal = 0;
      else if (aggOp.value === "sum") aggVal = Number(nums.reduce((a, b) => a + b, 0).toFixed(4));
      else if (aggOp.value === "avg") aggVal = Number((nums.reduce((a, b) => a + b, 0) / nums.length).toFixed(4));
      else if (aggOp.value === "min") aggVal = Math.min(...nums);
      else if (aggOp.value === "max") aggVal = Math.max(...nums);
    }
    outRows.push([...entry.keys, aggVal]);
  }
  outRows.sort((a, b) => Number(b[b.length - 1]) - Number(a[a.length - 1]));
  return { columns: outCols, rows: outRows };
});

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
      if (v === null || v === undefined || v === "") {
        nulls++;
      } else {
        nonNull++;
        distinct.add(String(v));
        const n = Number(v);
        if (Number.isFinite(n)) nums.push(n);
      }
    }
    const isNumeric = nums.length > 0 && nums.length === nonNull;
    const sum = isNumeric ? nums.reduce((a, b) => a + b, 0) : null;
    return {
      name: col,
      nonNull,
      nulls,
      distinct: distinct.size,
      min: isNumeric ? Math.min(...nums) : "-",
      max: isNumeric ? Math.max(...nums) : "-",
      sum: sum !== null ? Number(sum.toFixed(4)) : "-",
      avg: sum !== null ? Number((sum / nums.length).toFixed(4)) : "-",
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

        <div class="flex items-center gap-2">
          <button
            type="button"
            class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1"
            @click="
              subTab === 'group'
                ? exportCsv(groupedResult.columns, groupedResult.rows, `snapshot-grouped-${snapshot.id}.csv`)
                : exportCsv(snapshot.columns, filteredRows, `snapshot-filtered-${snapshot.id}.csv`)
            "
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
              class="w-32 rounded border dbn-input px-2 py-1 text-xs"
              placeholder="Value..."
              @input="pageIndex = 0"
            />
            <button type="button" class="p-1 dbn-muted hover:text-rose-400" @click="removeFilter(rule.id)">
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <!-- Sub-tab: Data -->
      <div v-if="subTab === 'data'" class="flex-1 flex flex-col overflow-hidden gap-2">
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
                <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-2.5 py-1 max-w-[260px] truncate">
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
  </div>
</template>
