<script setup lang="ts">
import { computed, ref } from "vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";

const props = defineProps<{
  columns: string[];
  rows: unknown[][];
}>();

type ChartKind = "bar" | "line" | "area" | "pie";
type AggKind = "sum" | "avg" | "count" | "min" | "max";

const chartType = ref<ChartKind>("bar");
const xCol = ref(props.columns[0] ?? "");
const yCol = ref(props.columns[1] ?? props.columns[0] ?? "");
const aggKind = ref<AggKind>("sum");
const maxCategories = ref(25);
const hoveredIdx = ref<number | null>(null);

const PALETTE = [
  "var(--dbn-chart-1)",
  "var(--dbn-chart-2)",
  "var(--dbn-chart-3)",
  "var(--dbn-chart-4)",
  "var(--dbn-chart-5)",
  "var(--dbn-chart-6)",
  "var(--dbn-chart-7)",
  "var(--dbn-chart-8)",
];

const colOptions = computed<SelectOption<string>[]>(() =>
  props.columns.map((c) => ({ value: c, label: c })),
);

const chartTypeOptions: SelectOption<string>[] = [
  { value: "bar", label: "Bar Chart" },
  { value: "line", label: "Line Chart" },
  { value: "area", label: "Area Chart" },
  { value: "pie", label: "Pie Chart" },
];

const aggOptions: SelectOption<string>[] = [
  { value: "sum", label: "Sum" },
  { value: "avg", label: "Average" },
  { value: "count", label: "Count" },
  { value: "min", label: "Min" },
  { value: "max", label: "Max" },
];

const seriesData = computed(() => {
  const xIdx = props.columns.indexOf(xCol.value);
  const yIdx = props.columns.indexOf(yCol.value);
  if (xIdx < 0) return [];

  const buckets = new Map<string, { count: number; nums: number[] }>();
  for (const r of props.rows) {
    const label = r[xIdx] === null || r[xIdx] === undefined ? "(null)" : String(r[xIdx]);
    if (!buckets.has(label)) buckets.set(label, { count: 0, nums: [] });
    const bucket = buckets.get(label)!;
    bucket.count++;
    if (yIdx >= 0) {
      const raw = r[yIdx];
      if (raw !== null && raw !== undefined && String(raw).trim() !== "") {
        const n = Number(raw);
        if (Number.isFinite(n)) bucket.nums.push(n);
      }
    }
  }

  const out: Array<{ label: string; value: number; count: number }> = [];
  for (const [label, bucket] of buckets.entries()) {
    const { count, nums } = bucket;
    let val = 0;
    if (aggKind.value === "count") val = count;
    else if (nums.length > 0) {
      if (aggKind.value === "sum") val = nums.reduce((a, b) => a + b, 0);
      else if (aggKind.value === "avg") val = nums.reduce((a, b) => a + b, 0) / nums.length;
      else if (aggKind.value === "min") val = nums.reduce((a, b) => (b < a ? b : a), nums[0]);
      else if (aggKind.value === "max") val = nums.reduce((a, b) => (b > a ? b : a), nums[0]);
    }
    out.push({ label, value: Number(val.toFixed(2)), count });
  }
  return out.slice(0, maxCategories.value);
});

const maxValue = computed(() =>
  seriesData.value.reduce((acc, d) => (d.value > acc ? d.value : acc), 1),
);

const totalSum = computed(() =>
  Math.max(1e-9, seriesData.value.reduce((s, d) => s + Math.max(0, d.value), 0)),
);

const linePoints = computed(() => {
  const items = seriesData.value;
  if (items.length === 0) return [];
  const w = 720;
  const h = 240;
  const padX = 48;
  const padY = 20;
  const plotW = w - padX * 2;
  const plotH = h - padY * 2;
  return items.map((d, i) => {
    const x = items.length === 1 ? padX + plotW / 2 : padX + (i / (items.length - 1)) * plotW;
    const y = padY + plotH - (Math.max(0, d.value) / maxValue.value) * plotH;
    return { x, y, ...d };
  });
});

const polylineStr = computed(() => linePoints.value.map((p) => `${p.x},${p.y}`).join(" "));
const areaPathStr = computed(() => {
  const pts = linePoints.value;
  if (pts.length === 0) return "";
  const baseY = 220;
  return `M ${pts[0].x},${baseY} ` + pts.map((p) => `L ${p.x},${p.y}`).join(" ") + ` L ${pts[pts.length - 1].x},${baseY} Z`;
});

const pieSlices = computed(() => {
  let angle = -Math.PI / 2;
  const cx = 140;
  const cy = 140;
  const r = 105;
  return seriesData.value.map((d, i) => {
    const frac = Math.max(0, d.value) / totalSum.value;
    const sweep = frac * Math.PI * 2;
    const x1 = cx + r * Math.cos(angle);
    const y1 = cy + r * Math.sin(angle);
    const endAngle = angle + sweep;
    const x2 = cx + r * Math.cos(endAngle);
    const y2 = cy + r * Math.sin(endAngle);
    const largeArc = sweep > Math.PI ? 1 : 0;
    const path =
      frac >= 0.9999
        ? `M ${cx},${cy - r} A ${r},${r} 0 1 1 ${cx - 0.01},${cy - r} Z`
        : `M ${cx},${cy} L ${x1},${y1} A ${r},${r} 0 ${largeArc} 1 ${x2},${y2} Z`;
    angle = endAngle;
    return {
      path,
      color: PALETTE[i % PALETTE.length],
      pct: (frac * 100).toFixed(1),
      ...d,
    };
  });
});
</script>

<template>
  <div class="flex flex-col gap-3 h-full overflow-hidden">
    <!-- Chart Controls -->
    <div class="grid grid-cols-12 gap-2.5 p-2.5 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
      <div class="col-span-3 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Chart Type</label>
        <AppSelect v-model="chartType" :options="chartTypeOptions" />
      </div>
      <div class="col-span-3 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Category (X Axis)</label>
        <AppSelect v-model="xCol" :options="colOptions" />
      </div>
      <div class="col-span-3 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Value (Y Axis)</label>
        <AppSelect v-model="yCol" :options="colOptions" />
      </div>
      <div class="col-span-3 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Aggregation</label>
        <AppSelect v-model="aggKind" :options="aggOptions" />
      </div>
    </div>

    <!-- Chart Canvas -->
    <div class="flex-1 rounded-lg border dbn-border dbn-panel p-4 flex flex-col justify-between overflow-auto">
      <div v-if="seriesData.length === 0" class="dbn-muted m-auto">No data available to chart.</div>

      <!-- Bar Chart -->
      <div v-else-if="chartType === 'bar'" class="w-full h-full flex flex-col">
        <svg viewBox="0 0 760 280" class="w-full flex-1 min-h-[240px]">
          <line x1="48" y1="220" x2="730" y2="220" stroke="currentColor" stroke-opacity="0.2" />
          <line x1="48" y1="20" x2="48" y2="220" stroke="currentColor" stroke-opacity="0.2" />
          <g v-for="(d, idx) in seriesData" :key="d.label">
            <rect
              :x="56 + idx * ((664 / seriesData.length))"
              :y="220 - (Math.max(0, d.value) / maxValue) * 190"
              :width="Math.max(8, 664 / seriesData.length - 8)"
              :height="Math.max(2, (Math.max(0, d.value) / maxValue) * 190)"
              :fill="PALETTE[idx % PALETTE.length]"
              :opacity="hoveredIdx === null || hoveredIdx === idx ? 0.9 : 0.45"
              rx="3"
              class="cursor-pointer transition-opacity"
              @mouseenter="hoveredIdx = idx"
              @mouseleave="hoveredIdx = null"
            />
            <text
              :x="56 + idx * (664 / seriesData.length) + Math.max(8, 664 / seriesData.length - 8) / 2"
              y="238"
              text-anchor="middle"
              fill="currentColor"
              fill-opacity="0.7"
              font-size="9"
            >
              {{ d.label.slice(0, 10) }}
            </text>
          </g>
        </svg>
      </div>

      <!-- Line / Area Chart -->
      <div v-else-if="chartType === 'line' || chartType === 'area'" class="w-full h-full flex flex-col">
        <svg viewBox="0 0 760 270" class="w-full flex-1 min-h-[240px]">
          <line x1="48" y1="220" x2="710" y2="220" stroke="currentColor" stroke-opacity="0.2" />
          <line x1="48" y1="20" x2="48" y2="220" stroke="currentColor" stroke-opacity="0.2" />
          <path v-if="chartType === 'area'" :d="areaPathStr" fill="var(--dbn-chart-1)" fill-opacity="0.2" />
          <polyline :points="polylineStr" fill="none" stroke="var(--dbn-chart-1)" stroke-width="2.5" />
          <g v-for="(pt, idx) in linePoints" :key="pt.label">
            <circle
              :cx="pt.x"
              :cy="pt.y"
              :r="hoveredIdx === idx ? 5.5 : 3.5"
              fill="var(--dbn-chart-1)"
              class="cursor-pointer"
              @mouseenter="hoveredIdx = idx"
              @mouseleave="hoveredIdx = null"
            />
            <text
              v-if="linePoints.length <= 16 || idx % Math.ceil(linePoints.length / 12) === 0"
              :x="pt.x"
              y="238"
              text-anchor="middle"
              fill="currentColor"
              fill-opacity="0.7"
              font-size="9"
            >
              {{ pt.label.slice(0, 10) }}
            </text>
          </g>
        </svg>
      </div>

      <!-- Pie Chart -->
      <div v-else class="flex items-center gap-6 justify-center flex-wrap">
        <svg viewBox="0 0 280 280" class="w-64 h-64 flex-shrink-0">
          <path
            v-for="(sl, idx) in pieSlices"
            :key="sl.label"
            :d="sl.path"
            :fill="sl.color"
            :opacity="hoveredIdx === null || hoveredIdx === idx ? 0.92 : 0.45"
            class="cursor-pointer transition-opacity"
            @mouseenter="hoveredIdx = idx"
            @mouseleave="hoveredIdx = null"
          />
        </svg>
        <div class="space-y-1 max-h-60 overflow-y-auto pr-2">
          <div
            v-for="(sl, idx) in pieSlices"
            :key="sl.label"
            class="flex items-center gap-2 text-xs cursor-pointer"
            @mouseenter="hoveredIdx = idx"
            @mouseleave="hoveredIdx = null"
          >
            <span class="w-3 h-3 rounded-sm flex-shrink-0" :style="{ backgroundColor: sl.color }" />
            <span class="truncate max-w-[160px]">{{ sl.label }}</span>
            <span class="font-mono dbn-muted">{{ sl.value }} ({{ sl.pct }}%)</span>
          </div>
        </div>
      </div>

      <!-- Hover Readout -->
      <div class="pt-2 border-t dbn-border text-[11px] flex items-center justify-between dbn-muted">
        <span v-if="hoveredIdx !== null && seriesData[hoveredIdx]">
          <strong>{{ seriesData[hoveredIdx].label }}</strong>:
          {{ aggKind.toUpperCase() }} = <strong>{{ seriesData[hoveredIdx].value }}</strong>
          ({{ seriesData[hoveredIdx].count }} rows)
        </span>
        <span v-else>Hover over a bar, point, or slice to inspect exact values (top {{ maxCategories }} categories).</span>
      </div>
    </div>
  </div>
</template>
