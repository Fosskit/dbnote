<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { ArrowDown, ArrowUp, Camera, ChevronLeft, ChevronRight, Database, Maximize2, Play, Square, Trash2 } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import ProdConfirmDialog from "@/features/connections/ProdConfirmDialog.vue";
import SqlCodeEditor from "@/features/editor/SqlCodeEditor.vue";
import { classifySqlRiskClient } from "@/features/editor/sqlStatements";
import { confirmAction } from "@/composables/useConfirm";
import { isConnected } from "@/composables/useConnectionState";
import {
  api,
  type ConnectionConfig,
  type NotebookBlock,
  type NotebookSnapshot,
  type NotebookSnapshotPage,
  type QueryResult,
} from "@/lib/api";

const props = defineProps<{
  block: NotebookBlock;
  pageId: string;
  index: number;
  totalBlocks: number;
  connections: ConnectionConfig[];
}>();

const emit = defineEmits<{
  (e: "save"): void;
  (e: "move", direction: -1 | 1): void;
  (e: "delete"): void;
  (e: "open-popup", payload: { title: string; snapshotId?: string | null; liveSnapshot?: NotebookSnapshot | null }): void;
  (e: "export-to-table", payload: { columns: string[]; rows: unknown[][]; connectionId?: string | null; database?: string | null }): void;
}>();

const running = ref(false);
const activeQueryId = ref<string | null>(null);
let queryAbortController: AbortController | null = null;
const error = ref<string | null>(null);
const liveResult = ref<QueryResult | null>(null);
const snapshotPage = ref<NotebookSnapshotPage | null>(null);
const viewSource = ref<"auto" | "live" | "snapshot">("auto");
const pageIndex = ref(0);
const pageSize = ref(25);

const connOptions = computed<SelectOption<string>[]>(() => [
  { value: "", label: "Select connection..." },
  ...props.connections.map((c) => ({ value: c.id, label: c.name })),
]);

const blockConn = computed(() => props.connections.find((c) => c.id === props.block.connectionId) ?? null);
const blockDriver = computed(() => blockConn.value?.driver ?? "sqlite");
const prodConfirm = ref<{ open: boolean; sql: string; risk: "write" | "destructive" }>({
  open: false,
  sql: "",
  risk: "write",
});

const activeSource = computed<"live" | "snapshot" | null>(() => {
  if (viewSource.value === "live" && liveResult.value) return "live";
  if (viewSource.value === "snapshot" && props.block.snapshot) return "snapshot";
  if (liveResult.value) return "live";
  if (props.block.snapshot) return "snapshot";
  return null;
});

const displayedColumns = computed(() =>
  activeSource.value === "live"
    ? (liveResult.value?.columns ?? [])
    : (snapshotPage.value?.columns ?? props.block.snapshot?.columns ?? []),
);

const totalRows = computed(() =>
  activeSource.value === "live"
    ? (liveResult.value?.rows.length ?? 0)
    : (snapshotPage.value?.totalRows ?? props.block.snapshot?.totalRows ?? 0),
);

const totalPages = computed(() => Math.max(1, Math.ceil(totalRows.value / pageSize.value)));

const displayedRows = computed(() => {
  if (activeSource.value === "live") {
    const start = pageIndex.value * pageSize.value;
    return (liveResult.value?.rows ?? []).slice(start, start + pageSize.value);
  }
  return snapshotPage.value?.rows ?? [];
});

async function runBlock(overrideSql?: string, confirmedAllowDestructive = false, skipProdPrompt = false) {
  if (running.value) return;
  if (!props.block.connectionId) {
    error.value = "Select a connection first.";
    return;
  }
  if (!isConnected(props.block.connectionId)) {
    error.value = `"${blockConn.value?.name || "Selected connection"}" is disconnected. Connect to it in the Connections panel first.`;
    return;
  }
  const sqlToRun = overrideSql ?? props.block.sql;
  if (!skipProdPrompt && blockConn.value?.environment === "prod") {
    const risk = classifySqlRiskClient(sqlToRun, blockDriver.value);
    if (risk !== "read") {
      prodConfirm.value = { open: true, sql: sqlToRun, risk };
      return;
    }
  }
  const queryId = crypto.randomUUID();
  queryAbortController = new AbortController();
  activeQueryId.value = queryId;
  running.value = true;
  error.value = null;
  try {
    liveResult.value = await api.executeQuery(
      props.block.connectionId,
      sqlToRun,
      confirmedAllowDestructive,
      props.block.database ?? undefined,
      { queryId, signal: queryAbortController.signal },
    );
    viewSource.value = "live";
    pageIndex.value = 0;
    emit("save");
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      error.value = "Query cancelled.";
    } else {
      error.value = err instanceof Error ? err.message : String(err);
    }
  } finally {
    running.value = false;
    activeQueryId.value = null;
    queryAbortController = null;
  }
}

async function cancelBlock() {
  const qid = activeQueryId.value;
  queryAbortController?.abort();
  if (qid) {
    await api.cancelQuery(qid).catch(() => undefined);
  }
}

onBeforeUnmount(() => {
  if (running.value) {
    void cancelBlock();
  }
});

async function saveSnapshot() {
  if (!liveResult.value) return;
  const oldId = props.block.snapshot?.id;
  const snap: NotebookSnapshot = {
    id: crypto.randomUUID(),
    blockId: props.block.id,
    pageId: props.pageId,
    createdAt: new Date().toISOString(),
    columns: liveResult.value.columns,
    rows: liveResult.value.rows,
    totalRows: liveResult.value.rows.length,
    executionTimeMs: liveResult.value.executionTimeMs,
    sql: props.block.sql,
    connectionId: props.block.connectionId ?? null,
    database: props.block.database ?? null,
  };
  const meta = await api.saveSnapshot(snap);
  props.block.snapshot = meta;
  emit("save");
  if (oldId) await api.deleteSnapshot(oldId).catch(() => undefined);
  await loadSnapshotSlice(0);
  viewSource.value = "snapshot";
}

async function loadSnapshotSlice(nextIdx: number) {
  if (!props.block.snapshot) return;
  pageIndex.value = Math.max(0, nextIdx);
  snapshotPage.value = await api.loadSnapshotPage(
    props.block.snapshot.id,
    pageIndex.value * pageSize.value,
    pageSize.value,
  );
}

function changePage(nextIdx: number) {
  const clamped = Math.max(0, Math.min(totalPages.value - 1, nextIdx));
  if (activeSource.value === "snapshot") {
    void loadSnapshotSlice(clamped);
  } else {
    pageIndex.value = clamped;
  }
}

function openPopup() {
  if (activeSource.value === "snapshot" && props.block.snapshot) {
    emit("open-popup", { title: props.block.title || `Step ${props.index + 1}`, snapshotId: props.block.snapshot.id });
  } else if (liveResult.value) {
    emit("open-popup", {
      title: props.block.title || `Step ${props.index + 1}`,
      liveSnapshot: {
        id: `live-${props.block.id}`,
        blockId: props.block.id,
        pageId: props.pageId,
        createdAt: new Date().toISOString(),
        columns: liveResult.value.columns,
        rows: liveResult.value.rows,
        totalRows: liveResult.value.rows.length,
        executionTimeMs: liveResult.value.executionTimeMs,
        sql: props.block.sql,
      },
    });
  }
}

if (props.block.snapshot) {
  void loadSnapshotSlice(0);
}

const blockMenu = reactive<{ open: boolean; x: number; y: number; items: ContextMenuItem[] }>({
  open: false,
  x: 0,
  y: 0,
  items: [],
});

function openBlockMenu(ev: MouseEvent) {
  blockMenu.x = ev.clientX;
  blockMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [];
  if (props.block.kind === "sql") {
    items.push(
      { id: "run", label: "Run Block", icon: "play", disabled: running.value },
      { id: "snapshot", label: "Save Snapshot", icon: "camera", disabled: !liveResult.value },
      { id: "div-run", label: "", divider: true },
    );
  }
  items.push(
    { id: "move-up", label: "Move Up", disabled: props.index === 0 },
    { id: "move-down", label: "Move Down", disabled: props.index >= props.totalBlocks - 1 },
    { id: "div-copy", label: "", divider: true },
    { id: "copy-content", label: props.block.kind === "sql" ? "Copy SQL" : "Copy Note", icon: "copy" },
    { id: "div-del", label: "", divider: true },
    { id: "delete", label: "Delete Block", icon: "trash", danger: true },
  );
  blockMenu.items = items;
  blockMenu.open = true;
}

async function requestDeleteBlock() {
  const ok = await confirmAction({
    title: "Delete Block",
    message: `Delete block "${props.block.title || `#${props.index + 1}`}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  emit("delete");
}

async function onSelectBlockMenu(id: string) {
  if (id === "run") await runBlock();
  else if (id === "snapshot") await saveSnapshot();
  else if (id === "move-up") emit("move", -1);
  else if (id === "move-down") emit("move", 1);
  else if (id === "copy-content") {
    const text = props.block.kind === "sql" ? props.block.sql : props.block.notes;
    await navigator.clipboard?.writeText(text ?? "").catch(() => undefined);
  } else if (id === "delete") {
    await requestDeleteBlock();
  }
}
</script>

<template>
  <div class="rounded-lg border dbn-border dbn-panel text-xs" @contextmenu.prevent.stop="openBlockMenu($event)">
    <div class="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b dbn-border dbn-elevated rounded-t-lg">
      <div class="flex items-center gap-2 flex-1 min-w-0">
        <span class="font-mono px-1.5 py-0.5 rounded dbn-panel border dbn-border dbn-muted">#{{ index + 1 }}</span>
        <input
          v-model="block.title"
          class="rounded border dbn-input px-2 py-1 text-xs w-44"
          placeholder="Step title..."
          @blur="emit('save')"
        />
        <div v-if="block.kind === 'sql'" class="w-48">
          <AppSelect
            :model-value="block.connectionId ?? ''"
            :options="connOptions"
            @update:model-value="block.connectionId = String($event) || null; emit('save')"
          />
        </div>
        <input
          v-if="block.kind === 'sql'"
          :value="block.database ?? ''"
          class="rounded border dbn-input px-2 py-1 text-xs w-32"
          placeholder="Database"
          @input="block.database = ($event.target as HTMLInputElement).value || null"
          @blur="emit('save')"
        />
        <span
          v-if="block.kind === 'sql' && blockConn?.environment === 'prod'"
          class="px-1.5 py-0.5 rounded border dbn-badge-prod font-semibold text-[11px] uppercase"
        >
          PROD
        </span>
      </div>

      <div class="flex items-center gap-1">
        <template v-if="block.kind === 'sql'">
          <button
            v-if="running"
            type="button"
            class="px-2.5 py-1 rounded dbn-btn-danger inline-flex items-center gap-1"
            @click="cancelBlock()"
          >
            <Square class="w-3 h-3 fill-current" /> Cancel
          </button>
          <button
            v-else
            type="button"
            class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1"
            @click="runBlock()"
          >
            <Play class="w-3 h-3" /> Run
          </button>
          <button
            type="button"
            :disabled="!liveResult"
            class="px-2 py-1 rounded border dbn-border inline-flex items-center gap-1 disabled:opacity-40"
            @click="saveSnapshot"
          >
            <Camera class="w-3 h-3" /> Snapshot JSON
          </button>
        </template>
        <button type="button" aria-label="Move block up" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] disabled:opacity-30" :disabled="index === 0" @click="emit('move', -1)">
          <ArrowUp class="w-3.5 h-3.5" />
        </button>
        <button type="button" aria-label="Move block down" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)] disabled:opacity-30" :disabled="index >= totalBlocks - 1" @click="emit('move', 1)">
          <ArrowDown class="w-3.5 h-3.5" />
        </button>
        <button type="button" aria-label="Delete block" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-red-400" @click="requestDeleteBlock">
          <Trash2 class="w-3.5 h-3.5" />
        </button>
      </div>
    </div>

    <div class="p-3 space-y-2">
      <SqlCodeEditor
        v-if="block.kind === 'sql'"
        :model-value="block.sql"
        :connection-id="block.connectionId"
        :database="block.database"
        :driver="blockDriver"
        min-height="110px"
        compact
        @update:model-value="block.sql = $event"
        @run="runBlock($event)"
        @blur="emit('save')"
      />
      <textarea
        v-else
        v-model="block.notes"
        rows="3"
        class="w-full rounded border dbn-input p-2.5 text-xs focus:ring-1 focus:ring-[var(--dbn-accent)]"
        placeholder="Step notes..."
        @blur="emit('save')"
      />

      <div v-if="error" class="rounded border dbn-alert-error px-3 py-1.5">{{ error }}</div>

      <div v-if="block.kind === 'sql' && (liveResult || block.snapshot)" class="border dbn-border rounded overflow-hidden">
        <div class="flex items-center justify-between px-2.5 py-1.5 dbn-elevated border-b dbn-border">
          <div class="flex items-center gap-1.5">
            <button
              v-if="liveResult"
              type="button"
              class="px-2 py-0.5 rounded"
              :class="activeSource === 'live' ? 'dbn-accent-btn' : 'dbn-muted'"
              @click="viewSource = 'live'; pageIndex = 0"
            >
              Live ({{ liveResult.rows.length }})
            </button>
            <button
              v-if="block.snapshot"
              type="button"
              class="px-2 py-0.5 rounded"
              :class="activeSource === 'snapshot' ? 'dbn-accent-btn' : 'dbn-muted'"
              @click="viewSource = 'snapshot'; loadSnapshotSlice(0)"
            >
              Snapshot ({{ block.snapshot.totalRows }})
            </button>
          </div>
          <div class="flex items-center gap-1">
            <button
              v-if="activeSource === 'live' && liveResult && liveResult.columns.length > 0"
              type="button"
              class="px-2 py-0.5 rounded border dbn-border inline-flex items-center gap-1"
              @click="
                emit('export-to-table', {
                  columns: liveResult.columns,
                  rows: liveResult.rows,
                  connectionId: block.connectionId,
                  database: block.database,
                })
              "
            >
              <Database class="w-3 h-3" /> Export to Table
            </button>
            <button type="button" class="px-2 py-0.5 rounded border dbn-border inline-flex items-center gap-1" @click="openPopup">
              <Maximize2 class="w-3 h-3" /> Popup & Export
            </button>
          </div>
        </div>

        <div v-if="displayedColumns.length > 0" class="max-h-64 overflow-auto">
          <table class="w-full border-collapse">
            <thead class="sticky top-0 dbn-elevated border-b dbn-border">
              <tr>
                <th class="px-2 py-1 text-left dbn-muted border-r dbn-border w-10">#</th>
                <th v-for="col in displayedColumns" :key="col" class="px-2 py-1 text-left border-r dbn-border whitespace-nowrap">
                  {{ col }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, rIdx) in displayedRows" :key="rIdx" class="border-b dbn-border">
                <td class="px-2 py-1 font-mono dbn-muted border-r dbn-border">
                  {{ pageIndex * pageSize + rIdx + 1 }}
                </td>
                <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-2 py-1 font-mono border-r dbn-border max-w-[260px] truncate">
                  {{ cell === null || cell === undefined ? "NULL" : cell }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="totalRows > 0" class="flex items-center justify-between px-2.5 py-1.5 dbn-elevated border-t dbn-border dbn-muted">
          <span>{{ totalRows }} rows</span>
          <div class="flex items-center gap-1.5">
            <button type="button" aria-label="Previous page" class="w-6 h-6 flex items-center justify-center rounded border dbn-border dbn-hover disabled:opacity-40" :disabled="pageIndex <= 0" @click="changePage(pageIndex - 1)">
              <ChevronLeft class="w-3.5 h-3.5" />
            </button>
            <span>{{ pageIndex + 1 }} / {{ totalPages }}</span>
            <button type="button" aria-label="Next page" class="w-6 h-6 flex items-center justify-center rounded border dbn-border dbn-hover disabled:opacity-40" :disabled="pageIndex + 1 >= totalPages" @click="changePage(pageIndex + 1)">
              <ChevronRight class="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
    <ProdConfirmDialog
      :open="prodConfirm.open"
      :connection-name="blockConn?.name || 'Production'"
      :database="block.database || undefined"
      :sql="prodConfirm.sql"
      :risk="prodConfirm.risk"
      @cancel="prodConfirm.open = false"
      @confirm="
        (allowDestr) => {
          const sql = prodConfirm.sql;
          prodConfirm.open = false;
          void runBlock(sql, allowDestr, true);
        }
      "
    />

    <AppContextMenu
      :open="blockMenu.open"
      :x="blockMenu.x"
      :y="blockMenu.y"
      :items="blockMenu.items"
      @close="blockMenu.open = false"
      @select="onSelectBlockMenu"
    />
  </div>
</template>
