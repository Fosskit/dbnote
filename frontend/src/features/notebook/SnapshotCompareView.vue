<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import { api, type NotebookSnapshot, type SnapshotSummary } from "@/lib/api";

const props = defineProps<{
  baseSnapshot: NotebookSnapshot;
}>();

const allSnapshots = ref<SnapshotSummary[]>([]);
const otherId = ref("");
const otherSnapshot = ref<NotebookSnapshot | null>(null);
const keyColumn = ref("__row_index__");
const statusFilter = ref<"all" | "added" | "removed" | "modified">("all");
const loadingOther = ref(false);

const otherOptions = computed<SelectOption<string>[]>(() =>
  allSnapshots.value
    .filter((s) => s.id !== props.baseSnapshot.id)
    .map((s) => ({
      value: s.id,
      label: `${s.notebookName} / ${s.pageTitle} · ${s.blockTitle}`,
      hint: `${s.totalRows} rows`,
    })),
);

const keyOptions = computed<SelectOption<string>[]>(() => [
  { value: "__row_index__", label: "(Compare by Row Position)" },
  ...props.baseSnapshot.columns.map((c) => ({ value: c, label: `Key: ${c}` })),
]);

onMounted(async () => {
  allSnapshots.value = await api.listSnapshots().catch(() => []);
  const firstOther = allSnapshots.value.find((s) => s.id !== props.baseSnapshot.id);
  if (firstOther) otherId.value = firstOther.id;
});

let loadSeq = 0;

watch(otherId, async (id) => {
  const seq = ++loadSeq;
  otherSnapshot.value = null;
  if (!id) return;
  loadingOther.value = true;
  try {
    const loaded = await api.loadSnapshotRaw(id);
    if (seq === loadSeq) {
      otherSnapshot.value = loaded;
    }
  } catch {
    if (seq === loadSeq) {
      otherSnapshot.value = null;
    }
  } finally {
    if (seq === loadSeq) {
      loadingOther.value = false;
    }
  }
});

interface DiffRow {
  key: string;
  status: "added" | "removed" | "modified" | "unchanged";
  cells: Array<{ col: string; oldVal: unknown; newVal: unknown; changed: boolean }>;
}

const diffResult = computed(() => {
  if (!otherSnapshot.value) return { rows: [] as DiffRow[], added: 0, removed: 0, modified: 0, unchanged: 0 };
  const cols = Array.from(new Set([...props.baseSnapshot.columns, ...otherSnapshot.value.columns]));
  const baseIdxMap = new Map(props.baseSnapshot.columns.map((c, i) => [c, i]));
  const otherIdxMap = new Map(otherSnapshot.value.columns.map((c, i) => [c, i]));

  const makeRecordMap = (snap: NotebookSnapshot, idxMap: Map<string, number>) => {
    const map = new Map<string, unknown[]>();
    const kColIdx = keyColumn.value === "__row_index__" ? -1 : (idxMap.get(keyColumn.value) ?? -1);
    snap.rows.forEach((r, idx) => {
      const k = kColIdx >= 0 ? String(r[kColIdx] ?? `(null-${idx})`) : `Row #${idx + 1}`;
      map.set(k, r);
    });
    return map;
  };

  const baseMap = makeRecordMap(props.baseSnapshot, baseIdxMap);
  const otherMap = makeRecordMap(otherSnapshot.value, otherIdxMap);
  const allKeys = Array.from(new Set([...baseMap.keys(), ...otherMap.keys()]));

  const rows: DiffRow[] = [];
  let added = 0;
  let removed = 0;
  let modified = 0;
  let unchanged = 0;

  for (const k of allKeys) {
    const bRow = baseMap.get(k);
    const oRow = otherMap.get(k);
    if (!bRow && oRow) {
      added++;
      rows.push({
        key: k,
        status: "added",
        cells: cols.map((col) => {
          const oi = otherIdxMap.get(col);
          return { col, oldVal: null, newVal: oi !== undefined ? oRow[oi] : null, changed: true };
        }),
      });
    } else if (bRow && !oRow) {
      removed++;
      rows.push({
        key: k,
        status: "removed",
        cells: cols.map((col) => {
          const bi = baseIdxMap.get(col);
          return { col, oldVal: bi !== undefined ? bRow[bi] : null, newVal: null, changed: true };
        }),
      });
    } else if (bRow && oRow) {
      let anyChanged = false;
      const cells = cols.map((col) => {
        const bi = baseIdxMap.get(col);
        const oi = otherIdxMap.get(col);
        const oldVal = bi !== undefined ? bRow[bi] : null;
        const newVal = oi !== undefined ? oRow[oi] : null;
        const changed = String(oldVal ?? "") !== String(newVal ?? "");
        if (changed) anyChanged = true;
        return { col, oldVal, newVal, changed };
      });
      if (anyChanged) {
        modified++;
        rows.push({ key: k, status: "modified", cells });
      } else {
        unchanged++;
        rows.push({ key: k, status: "unchanged", cells });
      }
    }
  }
  return { rows, added, removed, modified, unchanged, cols };
});

const visibleRows = computed(() => {
  const filtered =
    statusFilter.value === "all"
      ? diffResult.value.rows
      : diffResult.value.rows.filter((r) => r.status === statusFilter.value);
  return filtered.slice(0, 500);
});
</script>

<template>
  <div class="flex flex-col gap-3 h-full overflow-hidden">
    <div class="grid grid-cols-12 gap-2.5 p-2.5 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
      <div class="col-span-6 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Compare With Snapshot</label>
        <AppSelect v-model="otherId" :options="otherOptions" placeholder="Select another snapshot..." />
      </div>
      <div class="col-span-4 space-y-1">
        <label class="text-[11px] dbn-muted uppercase">Match Rows By</label>
        <AppSelect v-model="keyColumn" :options="keyOptions" />
      </div>
      <div class="col-span-2 flex items-end justify-end">
        <span class="text-[11px] dbn-muted">{{ loadingOther ? "Loading..." : "" }}</span>
      </div>
    </div>

    <div v-if="otherSnapshot" class="flex items-center gap-2 flex-shrink-0">
      <button
        type="button"
        class="px-2.5 py-1 rounded border text-[11px]"
        :class="statusFilter === 'all' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
        @click="statusFilter = 'all'"
      >
        All ({{ diffResult.rows.length }})
      </button>
      <button
        type="button"
        class="px-2.5 py-1 rounded border text-[11px] dbn-text-success"
        :class="statusFilter === 'added' ? 'border-emerald-400 bg-emerald-500/20' : 'dbn-border dbn-elevated'"
        @click="statusFilter = 'added'"
      >
        Added ({{ diffResult.added }})
      </button>
      <button
        type="button"
        class="px-2.5 py-1 rounded border text-[11px] dbn-text-danger"
        :class="statusFilter === 'removed' ? 'border-rose-400 bg-rose-500/20' : 'dbn-border dbn-elevated'"
        @click="statusFilter = 'removed'"
      >
        Removed ({{ diffResult.removed }})
      </button>
      <button
        type="button"
        class="px-2.5 py-1 rounded border text-[11px] dbn-text-warning"
        :class="statusFilter === 'modified' ? 'border-amber-400 bg-amber-500/20' : 'dbn-border dbn-elevated'"
        @click="statusFilter = 'modified'"
      >
        Modified ({{ diffResult.modified }})
      </button>
      <span class="text-[11px] dbn-muted ml-2">Unchanged: {{ diffResult.unchanged }}</span>
    </div>

    <div class="flex-1 overflow-auto rounded-lg border dbn-border">
      <div v-if="!otherSnapshot" class="p-6 text-center dbn-muted">
        Select another snapshot above to compare rows and cell changes.
      </div>
      <table v-else class="w-full text-left border-collapse font-mono text-[11px]">
        <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
          <tr>
            <th class="px-2.5 py-1.5">Key</th>
            <th class="px-2.5 py-1.5">Diff</th>
            <th v-for="col in diffResult.cols" :key="col" class="px-2.5 py-1.5 whitespace-nowrap">
              {{ col }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in visibleRows"
            :key="row.key"
            class="border-b dbn-border last:border-b-0"
            :class="
              row.status === 'added'
                ? 'bg-emerald-500/10'
                : row.status === 'removed'
                  ? 'bg-rose-500/10'
                  : row.status === 'modified'
                    ? 'bg-amber-500/5'
                    : ''
            "
          >
            <td class="px-2.5 py-1 font-semibold whitespace-nowrap">{{ row.key }}</td>
            <td class="px-2.5 py-1 uppercase text-[11px]">{{ row.status }}</td>
            <td
              v-for="cell in row.cells"
              :key="cell.col"
              class="px-2.5 py-1 max-w-[220px] truncate"
              :class="row.status === 'modified' && cell.changed ? 'dbn-alert-warning' : ''"
            >
              <template v-if="row.status === 'modified' && cell.changed">
                <span class="line-through opacity-60 mr-1">{{ cell.oldVal ?? "NULL" }}</span>
                <span>→ {{ cell.newVal ?? "NULL" }}</span>
              </template>
              <template v-else-if="row.status === 'added'">
                {{ cell.newVal ?? "" }}
              </template>
              <template v-else>
                {{ cell.oldVal ?? "" }}
              </template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
