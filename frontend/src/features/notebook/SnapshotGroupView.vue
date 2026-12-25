<script setup lang="ts">
import { computed, ref } from "vue";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Download, GripVertical, Plus, Search, X } from "lucide-vue-next";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";

const props = defineProps<{
  columns: string[];
  rows: unknown[][];
  snapshotId: string;
}>();

type AggMethod = "count" | "distinct" | "sum" | "avg" | "min" | "max" | "median" | "pct_total";

interface MetricSpec {
  id: string;
  column: string;
  method: AggMethod;
  alias: string;
}

const fieldSearch = ref("");
const groupByFields = ref<string[]>(props.columns[0] ? [props.columns[0]] : []);
const metrics = ref<MetricSpec[]>([
  {
    id: crypto.randomUUID(),
    column: props.columns[1] ?? props.columns[0] ?? "*",
    method: "count",
    alias: "",
  },
]);

const draggingField = ref<string | null>(null);
const dropHoverZone = ref<"group" | "metric" | null>(null);
const sortIndex = ref<number | null>(null);
const sortDir = ref<"asc" | "desc">("desc");

const METHOD_OPTIONS: SelectOption<string>[] = [
  { value: "count", label: "COUNT" },
  { value: "distinct", label: "COUNT DISTINCT" },
  { value: "sum", label: "SUM" },
  { value: "avg", label: "AVG" },
  { value: "min", label: "MIN" },
  { value: "max", label: "MAX" },
  { value: "median", label: "MEDIAN" },
  { value: "pct_total", label: "% OF TOTAL" },
];

const metricColOptions = computed<SelectOption<string>[]>(() => [
  { value: "*", label: "* (All Rows)" },
  ...props.columns.map((c) => ({ value: c, label: c })),
]);

const numericColumns = computed(() => {
  const set = new Set<string>();
  const sample = props.rows.slice(0, 100);
  props.columns.forEach((col, idx) => {
    let seen = 0;
    let num = 0;
    for (const r of sample) {
      const v = r[idx];
      if (v === null || v === undefined || v === "") continue;
      seen++;
      if (Number.isFinite(Number(v))) num++;
    }
    if (seen > 0 && num === seen) set.add(col);
  });
  return set;
});

const visibleFields = computed(() => {
  const q = fieldSearch.value.trim().toLowerCase();
  return props.columns.filter((c) => !q || c.toLowerCase().includes(q));
});

function onDragStartField(ev: DragEvent, field: string) {
  draggingField.value = field;
  ev.dataTransfer?.setData("text/plain", field);
}

function addGroupField(field: string) {
  if (!groupByFields.value.includes(field)) {
    groupByFields.value.push(field);
  }
}

function removeGroupField(field: string) {
  groupByFields.value = groupByFields.value.filter((f) => f !== field);
}

function moveGroupField(idx: number, dir: -1 | 1) {
  const target = idx + dir;
  if (target < 0 || target >= groupByFields.value.length) return;
  const copy = [...groupByFields.value];
  const [item] = copy.splice(idx, 1);
  copy.splice(target, 0, item);
  groupByFields.value = copy;
}

function addMetricField(field: string) {
  const isNum = numericColumns.value.has(field);
  metrics.value.push({
    id: crypto.randomUUID(),
    column: field,
    method: isNum ? "sum" : "count",
    alias: "",
  });
}

function removeMetric(id: string) {
  if (metrics.value.length <= 1) return;
  metrics.value = metrics.value.filter((m) => m.id !== id);
}

function onDropToZone(ev: DragEvent, zone: "group" | "metric") {
  dropHoverZone.value = null;
  const field = ev.dataTransfer?.getData("text/plain") || draggingField.value;
  draggingField.value = null;
  if (!field) return;
  if (zone === "group") addGroupField(field);
  else addMetricField(field);
}

function metricLabel(m: MetricSpec): string {
  if (m.alias.trim()) return m.alias.trim();
  if (m.method === "count") return m.column === "*" ? "row_count" : `count_${m.column}`;
  if (m.method === "pct_total") return `pct_${m.column}`;
  return `${m.method}_${m.column}`;
}

function toFiniteNums(vals: unknown[]): number[] {
  const out: number[] = [];
  for (const v of vals) {
    if (v === null || v === undefined || String(v).trim() === "") continue;
    const n = Number(v);
    if (Number.isFinite(n)) out.push(n);
  }
  return out;
}

function computeMetricValue(vals: unknown[], method: AggMethod, grandSum: number): number {
  if (method === "count") return vals.length;
  if (method === "distinct") return new Set(vals.map((v) => String(v ?? ""))).size;
  const nums = toFiniteNums(vals);
  if (nums.length === 0) return 0;
  if (method === "sum") return Number(nums.reduce((a, b) => a + b, 0).toFixed(4));
  if (method === "avg") return Number((nums.reduce((a, b) => a + b, 0) / nums.length).toFixed(4));
  if (method === "min") return nums.reduce((a, b) => (b < a ? b : a), nums[0]);
  if (method === "max") return nums.reduce((a, b) => (b > a ? b : a), nums[0]);
  if (method === "median") {
    const sorted = [...nums].sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 === 0
      ? Number(((sorted[mid - 1] + sorted[mid]) / 2).toFixed(4))
      : sorted[mid];
  }
  if (method === "pct_total") {
    const s = nums.reduce((a, b) => a + b, 0);
    return grandSum > 0 ? Number(((s / grandSum) * 100).toFixed(2)) : 0;
  }
  return 0;
}

const groupedResult = computed(() => {
  const gIndices = groupByFields.value.map((f) => props.columns.indexOf(f)).filter((i) => i >= 0);
  const activeMetrics = metrics.value;
  const mIndices = activeMetrics.map((m) => (m.column === "*" ? -1 : props.columns.indexOf(m.column)));

  // Precompute grand sums for pct_total metrics
  const grandSums = activeMetrics.map((m, idx) => {
    if (m.method !== "pct_total") return 0;
    const cIdx = mIndices[idx];
    if (cIdx < 0) return props.rows.length;
    return props.rows.reduce((sum, r) => {
      const n = Number(r[cIdx]);
      return sum + (Number.isFinite(n) ? n : 0);
    }, 0);
  });

  const buckets = new Map<string, { keys: unknown[]; metricVals: unknown[][] }>();
  for (const row of props.rows) {
    const keys = gIndices.length > 0 ? gIndices.map((gi) => row[gi] ?? null) : ["(All Rows)"];
    const bucketKey = keys.map((k) => (k === null ? "__NULL__" : String(k))).join("\u0000");
    if (!buckets.has(bucketKey)) {
      buckets.set(bucketKey, { keys, metricVals: activeMetrics.map(() => []) });
    }
    const bucket = buckets.get(bucketKey)!;
    activeMetrics.forEach((_m, idx) => {
      const cIdx = mIndices[idx];
      bucket.metricVals[idx].push(cIdx >= 0 ? row[cIdx] : 1);
    });
  }

  const outCols = [
    ...(groupByFields.value.length > 0 ? groupByFields.value : ["Scope"]),
    ...activeMetrics.map(metricLabel),
  ];

  let outRows: unknown[][] = [];
  for (const entry of buckets.values()) {
    const aggValues = activeMetrics.map((m, idx) =>
      computeMetricValue(entry.metricVals[idx], m.method, grandSums[idx]),
    );
    outRows.push([...entry.keys, ...aggValues]);
  }

  const activeSortIdx = sortIndex.value ?? outCols.length - 1;
  outRows = [...outRows].sort((a, b) => {
    const av = a[activeSortIdx];
    const bv = b[activeSortIdx];
    const an = Number(av);
    const bn = Number(bv);
    const cmp =
      av !== null && bv !== null && Number.isFinite(an) && Number.isFinite(bn)
        ? an - bn
        : String(av ?? "").localeCompare(String(bv ?? ""));
    return sortDir.value === "asc" ? cmp : -cmp;
  });

  // Grand total footer
  const keyCount = Math.max(1, groupByFields.value.length);
  const totals: unknown[] = Array.from({ length: keyCount }, (_v, i) => (i === 0 ? "Total" : ""));
  activeMetrics.forEach((m, idx) => {
    const colIdx = keyCount + idx;
    if (m.method === "count" || m.method === "sum") {
      const total = outRows.reduce((s, r) => s + Number(r[colIdx] ?? 0), 0);
      totals.push(Number(total.toFixed(4)));
    } else if (m.method === "pct_total") {
      totals.push(100);
    } else {
      totals.push("-");
    }
  });

  return { columns: outCols, rows: outRows, totals };
});

function toggleSort(idx: number) {
  if (sortIndex.value === idx) {
    sortDir.value = sortDir.value === "asc" ? "desc" : "asc";
  } else {
    sortIndex.value = idx;
    sortDir.value = "desc";
  }
}

function exportGroupedCsv() {
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const csv = [
    groupedResult.value.columns.map(esc).join(","),
    ...groupedResult.value.rows.map((r) => r.map(esc).join(",")),
  ].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `snapshot-grouped-${props.snapshotId}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}
</script>

<template>
  <div class="flex flex-col md:flex-row h-full gap-3 overflow-hidden">
    <!-- Left: Draggable Fields Palette -->
    <aside class="w-full md:w-56 max-h-56 md:max-h-none flex-shrink-0 rounded-lg border dbn-border dbn-elevated flex flex-col overflow-hidden">
      <div class="px-2.5 py-2 border-b dbn-border font-semibold text-[11px] uppercase tracking-wider dbn-muted">
        Fields ({{ columns.length }})
      </div>
      <div class="p-2 border-b dbn-border">
        <div class="relative">
          <Search class="w-3 h-3 dbn-muted absolute left-2 top-1.5" />
          <input
            v-model="fieldSearch"
            class="w-full rounded border dbn-input pl-6 pr-2 py-1 text-[11px]"
            placeholder="Filter fields..."
          />
        </div>
      </div>
      <div class="flex-1 overflow-y-auto p-1.5 space-y-1">
        <div
          v-for="field in visibleFields"
          :key="field"
          draggable="true"
          class="group flex items-center justify-between gap-1 px-2 py-1.5 rounded border dbn-border dbn-panel cursor-grab active:cursor-grabbing hover:opacity-90"
          @dragstart="onDragStartField($event, field)"
        >
          <span class="flex items-center gap-1.5 min-w-0">
            <GripVertical class="w-3 h-3 dbn-muted flex-shrink-0" />
            <span
              class="text-[11px] font-mono px-1 rounded border dbn-border flex-shrink-0"
              :class="numericColumns.has(field) ? 'dbn-text-info' : 'dbn-text-warning'"
            >
              {{ numericColumns.has(field) ? "#" : "Aa" }}
            </span>
            <span class="truncate font-mono text-[11px]">{{ field }}</span>
          </span>
          <span class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 flex items-center gap-0.5 flex-shrink-0">
            <button
              type="button"
              class="px-1 py-0.5 rounded dbn-elevated text-[11px]"
              title="Add to Group By"
              @click="addGroupField(field)"
            >
              +G
            </button>
            <button
              type="button"
              class="px-1 py-0.5 rounded dbn-elevated text-[11px]"
              title="Add to Metrics"
              @click="addMetricField(field)"
            >
              +M
            </button>
          </span>
        </div>
      </div>
    </aside>

    <!-- Right: Dropzones + Grouped Table -->
    <div class="flex-1 flex flex-col gap-2.5 min-w-0 overflow-hidden">
      <!-- Group By Dropzone -->
      <div
        class="rounded-lg border p-2.5 transition-colors flex-shrink-0"
        :class="
          dropHoverZone === 'group'
            ? 'border-sky-400 bg-sky-500/10'
            : 'dbn-border dbn-elevated'
        "
        @dragover.prevent="dropHoverZone = 'group'"
        @dragleave="dropHoverZone = null"
        @drop.prevent="onDropToZone($event, 'group')"
      >
        <div class="flex items-center justify-between mb-1.5">
          <span class="text-[11px] font-semibold uppercase tracking-wider dbn-muted">
            Group By (Drag fields here)
          </span>
          <button
            v-if="groupByFields.length > 0"
            type="button"
            class="text-[11px] dbn-muted hover:opacity-100"
            @click="groupByFields = []"
          >
            Clear
          </button>
        </div>

        <div class="flex flex-wrap gap-1.5 min-h-[28px] items-center">
          <div
            v-for="(field, idx) in groupByFields"
            :key="field"
            class="inline-flex items-center gap-1 px-2 py-1 rounded-md dbn-accent-active text-[11px] font-mono"
          >
            <button
              v-if="idx > 0"
              type="button"
              class="opacity-75 hover:opacity-100"
              title="Move Left"
              @click="moveGroupField(idx, -1)"
            >
              <ArrowLeft class="w-2.5 h-2.5" />
            </button>
            <span>{{ field }}</span>
            <button
              v-if="idx < groupByFields.length - 1"
              type="button"
              class="opacity-75 hover:opacity-100"
              title="Move Right"
              @click="moveGroupField(idx, 1)"
            >
              <ArrowRight class="w-2.5 h-2.5" />
            </button>
            <button type="button" class="ml-0.5 opacity-80 hover:opacity-100" @click="removeGroupField(field)">
              <X class="w-3 h-3" />
            </button>
          </div>
          <span v-if="groupByFields.length === 0" class="text-[11px] dbn-muted italic">
            Drop fields here to group rows (or leave empty for overall totals)
          </span>
        </div>
      </div>

      <!-- Metrics / Values Dropzone -->
      <div
        class="rounded-lg border p-2.5 transition-colors flex-shrink-0"
        :class="
          dropHoverZone === 'metric'
            ? 'border-emerald-400 bg-emerald-500/10'
            : 'dbn-border dbn-elevated'
        "
        @dragover.prevent="dropHoverZone = 'metric'"
        @dragleave="dropHoverZone = null"
        @drop.prevent="onDropToZone($event, 'metric')"
      >
        <div class="flex items-center justify-between mb-1.5">
          <span class="text-[11px] font-semibold uppercase tracking-wider dbn-muted">
            Metrics / Aggregations (Drag fields here or click + Add Metric)
          </span>
          <div class="flex items-center gap-2">
            <button
              type="button"
              class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] inline-flex items-center gap-1"
              @click="addMetricField(columns[0] || '*')"
            >
              <Plus class="w-3 h-3" /> Add Metric
            </button>
            <button
              type="button"
              class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] inline-flex items-center gap-1"
              @click="exportGroupedCsv"
            >
              <Download class="w-3 h-3" /> Export CSV
            </button>
          </div>
        </div>

        <div class="space-y-1.5 max-h-32 overflow-y-auto">
          <div
            v-for="m in metrics"
            :key="m.id"
            class="flex items-center gap-2 flex-wrap"
          >
            <div class="w-36">
              <AppSelect v-model="m.method" :options="METHOD_OPTIONS" />
            </div>
            <div class="w-44">
              <AppSelect v-model="m.column" :options="metricColOptions" />
            </div>
            <input
              v-model="m.alias"
              class="w-40 rounded border dbn-input px-2 py-1 text-xs font-mono"
              :placeholder="metricLabel(m)"
            />
            <button
              v-if="metrics.length > 1"
              type="button"
              class="p-1 dbn-muted hover:text-[var(--dbn-danger)]"
              title="Remove metric"
              @click="removeMetric(m.id)"
            >
              <X class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      <!-- Grouped Output Table -->
      <div class="flex-1 overflow-auto rounded-lg border dbn-border">
        <table class="w-full text-left border-collapse font-mono text-[11px]">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
            <tr>
              <th
                v-for="(col, idx) in groupedResult.columns"
                :key="col"
                class="px-3 py-2 cursor-pointer whitespace-nowrap hover:opacity-80"
                @click="toggleSort(idx)"
              >
                <span class="inline-flex items-center gap-1">
                  <span>{{ col }}</span>
                  <ArrowUp v-if="(sortIndex ?? groupedResult.columns.length - 1) === idx && sortDir === 'asc'" class="w-3 h-3" />
                  <ArrowDown v-else-if="(sortIndex ?? groupedResult.columns.length - 1) === idx && sortDir === 'desc'" class="w-3 h-3" />
                </span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, rIdx) in groupedResult.rows" :key="rIdx" class="border-b dbn-border last:border-b-0">
              <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-3 py-1.5">
                {{ cell === null || cell === undefined ? "NULL" : String(cell) }}
              </td>
            </tr>
          </tbody>
          <tfoot class="sticky bottom-0 dbn-elevated border-t dbn-border font-semibold">
            <tr>
              <td v-for="(val, idx) in groupedResult.totals" :key="idx" class="px-3 py-1.5">
                {{ val }}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  </div>
</template>
