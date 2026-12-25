<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowDown, ArrowUp, Check, Copy, Download, Expand, MessageSquareCode, RefreshCw, RotateCcw, Search, Sparkles, Square, WrapText } from "lucide-vue-next";
import type { ConnectionConfig, QueryResult, TransactionStatus } from "../../lib/api";
import AppIcon from "../../components/ui/AppIcon.vue";
import AppSelect, { type SelectOption } from "../../components/ui/AppSelect.vue";
import SqlCodeEditor from "../editor/SqlCodeEditor.vue";
import { useSchemaCache } from "../editor/useSchemaCache";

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
}>();

const queryEditorRef = ref<InstanceType<typeof SqlCodeEditor> | null>(null);
const resultFilter = ref("");
const resultSortCol = ref<number | null>(null);
const resultSortDir = ref<"asc" | "desc">("asc");
const resultTableWrapRef = ref<HTMLElement | null>(null);
const resultScrollTop = ref(0);
const resultViewportHeight = ref(400);
const RESULT_ROW_HEIGHT = 28;
const RESULT_OVERSCAN = 20;
const { getCached: getCachedSchema } = useSchemaCache();

const activeDatabaseOptions = computed<SelectOption<string>[]>(() => {
  const cid = props.tab.connectionId || props.activeConnectionId;
  if (!cid) return [{ value: "", label: "No database" }];
  const cached = getCachedSchema(cid);
  const dbs = cached?.databases ?? [];
  return [{ value: "", label: "Select database..." }, ...dbs.map((d) => ({ value: d, label: d }))];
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
    if (resultTableWrapRef.value) resultTableWrapRef.value.scrollTop = 0;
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
</script>

<template>
  <div class="flex-1 min-h-0 flex flex-col">
    <!-- Unified Query Toolbar -->
    <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-panel text-xs flex-shrink-0">
      <div class="flex items-center gap-2 flex-wrap">
        <input
          v-if="tab.savedQueryId"
          :value="tab.title"
          aria-label="Query title"
          class="rounded-md border dbn-input px-2 py-1 text-xs font-medium w-36 focus:ring-1 focus:ring-[var(--dbn-accent)]"
          placeholder="Query title..."
          @input="emit('updateTitle', ($event.target as HTMLInputElement).value)"
          @blur="emit('persistTitle')"
        />
        <div class="flex items-center gap-1.5">
          <AppIcon name="server" size-class="w-3.5 h-3.5 dbn-text-info" />
          <div class="w-40">
            <AppSelect
              :model-value="tab.connectionId"
              :options="connectionOptions"
              placeholder="Select server..."
              @update:model-value="emit('selectServer', String($event))"
            />
          </div>
        </div>
        <div class="flex items-center gap-1.5">
          <AppIcon name="database" size-class="w-3.5 h-3.5 dbn-text-violet" />
          <div class="w-40">
            <AppSelect
              :model-value="tab.database ?? ''"
              :options="activeDatabaseOptions"
              placeholder="Select database..."
              @update:model-value="emit('updateDatabase', String($event) || undefined)"
            />
          </div>
        </div>
        <button
          v-if="(tab.connectionId || activeConnectionId) && activeConnection?.driver !== 'redis'"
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
          class="inline-flex items-center gap-1 px-2 py-0.5 rounded border dbn-badge-prod font-semibold text-[11px] uppercase tracking-wider"
          title="Connected to PRODUCTION server — write/destructive queries require confirmation"
        >
          <AppIcon name="shield" size-class="w-3 h-3 dbn-text-danger" /> PRODUCTION
        </span>
      </div>

      <div class="flex items-center gap-1 flex-wrap">
        <button
          type="button"
          aria-label="Find and Replace"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Find &amp; Replace (Ctrl+F)"
          @click="queryEditorRef?.openFind()"
        >
          <Search class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Toggle Comment"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Toggle Comment (Ctrl+/)"
          @click="queryEditorRef?.toggleComment()"
        >
          <MessageSquareCode class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Duplicate Line"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Duplicate Line (Ctrl+D)"
          @click="queryEditorRef?.duplicateLine()"
        >
          <Copy class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Expand Smart Selection"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Expand Smart Selection (Alt+Up)"
          @click="queryEditorRef?.expandSelection()"
        >
          <Expand class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Select Statement"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Select Statement (Ctrl+Shift+L)"
          @click="queryEditorRef?.selectStatement()"
        >
          <WrapText class="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Format SQL"
          class="w-7 h-7 flex items-center justify-center rounded border dbn-border dbn-elevated dbn-muted hover:opacity-100"
          title="Format SQL (Shift+Alt+F)"
          @click="queryEditorRef?.format()"
        >
          <Sparkles class="w-3.5 h-3.5" />
        </button>

        <div class="w-px h-4 dbn-divider mx-1" />

        <button
          type="button"
          class="px-2 py-1 rounded-md border dbn-border text-[11px]"
          :class="activeTx?.inTransaction ? 'dbn-alert-warning' : ''"
          @click="emit('toggleTx')"
        >
          Tx: {{ activeTx?.inTransaction ? `Manual (${activeTx.pendingStatements})` : "Auto" }}
        </button>
        <template v-if="activeTx?.inTransaction">
          <button
            type="button"
            class="px-2 py-1 rounded-md dbn-btn-success inline-flex items-center gap-1"
            @click="emit('commitTx')"
          >
            <Check class="w-3 h-3" /> Commit
          </button>
          <button
            type="button"
            class="px-2 py-1 rounded-md border dbn-border inline-flex items-center gap-1"
            @click="emit('rollbackTx')"
          >
            <RotateCcw class="w-3 h-3" /> Rollback
          </button>
        </template>
        <button
          type="button"
          class="px-2.5 py-1 rounded-md border dbn-border inline-flex items-center gap-1"
          title="Save"
          @click="emit('save')"
        >
          <AppIcon name="save" size-class="w-3.5 h-3.5" /> Save
        </button>
        <button
          v-if="tab.running"
          type="button"
          class="px-3 py-1 rounded-md dbn-btn-danger font-medium inline-flex items-center gap-1"
          @click="emit('cancel')"
        >
          <Square class="w-3 h-3 fill-current" /> Cancel
        </button>
        <button
          v-else
          type="button"
          class="px-3 py-1 rounded-md dbn-accent-btn font-medium inline-flex items-center gap-1"
          @click="emit('run')"
        >
          <AppIcon name="play" size-class="w-3.5 h-3.5" /> Run
        </button>
      </div>
    </div>

    <div class="flex-1 min-h-0 flex flex-col overflow-hidden">
      <SqlCodeEditor
        ref="queryEditorRef"
        :key="tab.id"
        class="flex-1 min-h-[160px]"
        :model-value="tab.sql ?? ''"
        :connection-id="tab.connectionId || activeConnectionId"
        :database="tab.database"
        :driver="activeConnection?.driver ?? 'sqlite'"
        :show-toolbar="false"
        flush
        min-height="200px"
        @update:model-value="emit('updateSql', $event)"
        @run="emit('run', $event)"
        @blur="emit('persistTitle')"
      />

      <div v-if="tab.error || tab.result" class="flex-shrink-0 border-t dbn-border p-3 space-y-3 max-h-[55%] overflow-auto">
        <div v-if="tab.error" class="rounded-md border dbn-alert-error px-3 py-2 text-xs">
          {{ tab.error }}
        </div>

        <div v-if="tab.result" class="border dbn-border rounded-md overflow-hidden dbn-panel flex flex-col">
          <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 border-b dbn-border dbn-elevated text-[11px]">
            <div class="flex items-center gap-2">
              <span class="dbn-muted">
                {{ filteredResultRows.length.toLocaleString() }} / {{ tab.result.rowCount.toLocaleString() }} rows · {{ tab.result.executionTimeMs }} ms
              </span>
              <div v-if="tab.result.columns.length > 0" class="relative w-48">
                <Search class="w-3 h-3 dbn-muted absolute left-2 top-1.5" />
                <input
                  v-model="resultFilter"
                  aria-label="Filter result rows"
                  class="w-full rounded border dbn-input pl-6 pr-2 py-0.5 text-[11px]"
                  placeholder="Filter result rows..."
                />
              </div>
            </div>
            <div v-if="tab.result.columns.length > 0" class="flex items-center gap-1.5">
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
            </div>
          </div>
          <div ref="resultTableWrapRef" class="overflow-auto max-h-[45vh]" @scroll.passive="onResultTableScroll">
            <table v-if="tab.result.columns.length > 0" class="w-full text-xs border-collapse">
              <thead class="sticky top-0 dbn-elevated border-b dbn-border z-10">
                <tr>
                  <th
                    v-for="(col, cIdx) in tab.result.columns"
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
                <tr v-if="virtualResult.topHeight > 0" aria-hidden="true">
                  <td :colspan="tab.result.columns.length" :style="{ height: `${virtualResult.topHeight}px`, padding: 0, border: 0 }" />
                </tr>
                <tr v-for="(row, idx) in virtualResult.rows" :key="virtualResult.start + idx" class="h-7 border-b dbn-border">
                  <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-3 py-1 font-mono border-r dbn-border">
                    {{ cell === null || cell === undefined ? "NULL" : cell }}
                  </td>
                </tr>
                <tr v-if="virtualResult.bottomHeight > 0" aria-hidden="true">
                  <td :colspan="tab.result.columns.length" :style="{ height: `${virtualResult.bottomHeight}px`, padding: 0, border: 0 }" />
                </tr>
              </tbody>
            </table>
            <div v-else class="p-3 text-xs dbn-muted">
              {{ tab.result.message || "Query executed successfully." }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
