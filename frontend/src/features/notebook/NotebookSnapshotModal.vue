<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ChevronLeft, ChevronRight, Download, FileJson, FileSpreadsheet, Table2, X } from "lucide-vue-next";
import AppModal from "@/components/ui/AppModal.vue";
import { api, type NotebookSnapshot } from "@/lib/api";

const props = defineProps<{
  open: boolean;
  title: string;
  snapshotId?: string | null;
  liveSnapshot?: NotebookSnapshot | null;
}>();

const emit = defineEmits<{ (e: "update:open", value: boolean): void }>();

const activeTab = ref<"table" | "json">("table");
const loading = ref(false);
const loadedSnapshot = ref<NotebookSnapshot | null>(null);
const pageIndex = ref(0);
const pageSize = ref(50);

const snapshot = computed(() => loadedSnapshot.value ?? props.liveSnapshot ?? null);
const totalPages = computed(() => Math.max(1, Math.ceil((snapshot.value?.rows.length ?? 0) / pageSize.value)));
const pagedRows = computed(() => {
  if (!snapshot.value) return [];
  const start = pageIndex.value * pageSize.value;
  return snapshot.value.rows.slice(start, start + pageSize.value);
});

const jsonPreview = computed(() => {
  if (!snapshot.value) return "";
  const records = pagedRows.value.map((row) => {
    const obj: Record<string, unknown> = {};
    snapshot.value!.columns.forEach((col, idx) => {
      obj[col] = row[idx] ?? null;
    });
    return obj;
  });
  return JSON.stringify(records, null, 2);
});

watch(
  () => [props.open, props.snapshotId, props.liveSnapshot],
  async ([isOpen]) => {
    if (!isOpen) return;
    pageIndex.value = 0;
    if (props.liveSnapshot && !props.snapshotId) {
      loadedSnapshot.value = props.liveSnapshot;
      return;
    }
    if (props.snapshotId) {
      loading.value = true;
      try {
        loadedSnapshot.value = await api.loadSnapshotRaw(props.snapshotId);
      } finally {
        loading.value = false;
      }
    }
  },
  { immediate: true },
);

function downloadFile(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function exportJson() {
  if (!snapshot.value) return;
  const records = snapshot.value.rows.map((row) => {
    const obj: Record<string, unknown> = {};
    snapshot.value!.columns.forEach((col, idx) => {
      obj[col] = row[idx] ?? null;
    });
    return obj;
  });
  downloadFile(JSON.stringify(records, null, 2), `${props.title || "snapshot"}.json`, "application/json");
}

function exportCsv() {
  if (!snapshot.value) return;
  const esc = (v: unknown) => {
    if (v === null || v === undefined) return "";
    const s = String(v);
    return s.includes(",") || s.includes('"') || s.includes("\n") ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [
    snapshot.value.columns.map(esc).join(","),
    ...snapshot.value.rows.map((r) => r.map(esc).join(",")),
  ].join("\r\n");
  downloadFile(csv, `${props.title || "snapshot"}.csv`, "text/csv;charset=utf-8");
}
</script>

<template>
  <AppModal :open="open" aria-label="Snapshot viewer" @close="emit('update:open', false)">
    <div class="w-full max-w-5xl h-[82vh] flex flex-col rounded-lg border dbn-elevated shadow-2xl">
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border flex-shrink-0 text-xs">
        <span class="font-semibold text-sm truncate">{{ title || "Snapshot Viewer" }}</span>
        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="px-2.5 py-1 rounded inline-flex items-center gap-1"
            :class="activeTab === 'table' ? 'dbn-accent-btn' : 'border dbn-border'"
            @click="activeTab = 'table'"
          >
            <Table2 class="w-3.5 h-3.5" /> Table
          </button>
          <button
            type="button"
            class="px-2.5 py-1 rounded inline-flex items-center gap-1"
            :class="activeTab === 'json' ? 'dbn-accent-btn' : 'border dbn-border'"
            @click="activeTab = 'json'"
          >
            <FileJson class="w-3.5 h-3.5" /> JSON
          </button>
          <button
            type="button"
            class="px-2.5 py-1 rounded border dbn-border inline-flex items-center gap-1"
            @click="exportJson"
          >
            <Download class="w-3.5 h-3.5" /> JSON
          </button>
          <button
            type="button"
            class="px-2.5 py-1 rounded border dbn-border inline-flex items-center gap-1"
            @click="exportCsv"
          >
            <FileSpreadsheet class="w-3.5 h-3.5" /> CSV
          </button>
          <button type="button" aria-label="Close" class="ml-2 w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('update:open', false)">
            <X class="w-4 h-4" />
          </button>
        </div>
      </div>

      <div v-if="loading" class="flex-1 flex items-center justify-center text-xs dbn-muted">Loading...</div>
      <template v-else-if="snapshot">
        <div v-if="activeTab === 'table'" class="flex-1 min-h-0 overflow-auto">
          <table class="w-full text-xs border-collapse">
            <thead class="sticky top-0 dbn-panel border-b dbn-border">
              <tr>
                <th class="px-2.5 py-1.5 text-left dbn-muted border-r dbn-border w-12">#</th>
                <th v-for="col in snapshot.columns" :key="col" class="px-2.5 py-1.5 text-left border-r dbn-border">
                  {{ col }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, rIdx) in pagedRows" :key="rIdx" class="border-b dbn-border">
                <td class="px-2.5 py-1 font-mono dbn-muted border-r dbn-border">
                  {{ pageIndex * pageSize + rIdx + 1 }}
                </td>
                <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-2.5 py-1 font-mono border-r dbn-border max-w-[300px] truncate">
                  {{ cell === null || cell === undefined ? "NULL" : cell }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <pre v-else class="flex-1 min-h-0 overflow-auto p-4 font-mono text-xs whitespace-pre-wrap">{{ jsonPreview }}</pre>

        <div class="flex items-center justify-between px-4 py-2 border-t dbn-border text-xs dbn-muted flex-shrink-0">
          <span>{{ snapshot.totalRows }} total rows</span>
          <div class="flex items-center gap-2">
            <button type="button" aria-label="Previous page" class="w-6 h-6 flex items-center justify-center rounded border dbn-border disabled:opacity-40" :disabled="pageIndex <= 0" @click="pageIndex--">
              <ChevronLeft class="w-3.5 h-3.5" />
            </button>
            <span>Page {{ pageIndex + 1 }} / {{ totalPages }}</span>
            <button type="button" aria-label="Next page" class="w-6 h-6 flex items-center justify-center rounded border dbn-border disabled:opacity-40" :disabled="pageIndex + 1 >= totalPages" @click="pageIndex++">
              <ChevronRight class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </template>
    </div>
  </AppModal>
</template>
