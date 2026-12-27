<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { CalendarClock, Plus } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import { api, type ConnectionConfig, type NotebookPage, type NotebookSnapshot } from "@/lib/api";
import NotebookBlockCard from "./NotebookBlockCard.vue";
import NotebookSnapshotModal from "./NotebookSnapshotModal.vue";

const props = defineProps<{
  pageId: string;
  diaryMode?: boolean;
  connections: ConnectionConfig[];
}>();

const emit = defineEmits<{
  (e: "title-updated", payload: { pageId: string; title: string }): void;
  (e: "export-to-table", payload: { columns: string[]; rows: unknown[][]; connectionId?: string | null; database?: string | null }): void;
}>();

const page = ref<NotebookPage | null>(null);
const loading = ref(false);
const popup = ref<{ open: boolean; title: string; snapshotId?: string | null; liveSnapshot?: NotebookSnapshot | null }>({
  open: false,
  title: "",
});

async function loadPage() {
  loading.value = true;
  try {
    page.value = await api.loadNotebookPage(props.pageId);
  } finally {
    loading.value = false;
  }
}

async function savePage() {
  if (!page.value) return;
  page.value.updatedAt = new Date().toISOString();
  page.value.blocks = page.value.blocks.map((b, idx) => ({ ...b, orderIndex: idx }));
  page.value = await api.saveNotebookPage(page.value);
  emit("title-updated", { pageId: page.value.id, title: page.value.title });
}

function addBlock(kind: "sql" | "note") {
  if (!page.value) return;
  const ts = new Date().toISOString();
  const prev = page.value.blocks[page.value.blocks.length - 1];
  page.value.blocks.push({
    id: crypto.randomUUID(),
    kind,
    title: kind === "sql" ? `Step ${page.value.blocks.length + 1}` : "Note",
    sql: "",
    notes: "",
    connectionId: prev?.connectionId ?? props.connections[0]?.id ?? null,
    database: prev?.database ?? null,
    orderIndex: page.value.blocks.length,
    createdAt: ts,
    updatedAt: ts,
  });
  void savePage();
}

function moveBlock(idx: number, dir: -1 | 1) {
  if (!page.value) return;
  const next = idx + dir;
  if (next < 0 || next >= page.value.blocks.length) return;
  const [item] = page.value.blocks.splice(idx, 1);
  page.value.blocks.splice(next, 0, item);
  void savePage();
}

async function deleteBlock(idx: number) {
  if (!page.value) return;
  const [removed] = page.value.blocks.splice(idx, 1);
  if (removed?.snapshot) await api.deleteSnapshot(removed.snapshot.id).catch(() => undefined);
  await savePage();
}

watch(() => props.pageId, () => void loadPage());
onMounted(() => void loadPage());

const pageMenu = reactive<{ open: boolean; x: number; y: number; items: ContextMenuItem[] }>({
  open: false,
  x: 0,
  y: 0,
  items: [],
});

function openPageMenu(ev: MouseEvent) {
  if (!page.value) return;
  pageMenu.x = ev.clientX;
  pageMenu.y = ev.clientY;
  pageMenu.items = [
    { id: "add-sql", label: "Add SQL Step", icon: "plus" },
    { id: "add-note", label: "Add Note", icon: "page" },
    { id: "div", label: "", divider: true },
    { id: "reload", label: "Reload Page", icon: "refresh" },
  ];
  pageMenu.open = true;
}

function onSelectPageMenu(id: string) {
  if (id === "add-sql") addBlock("sql");
  else if (id === "add-note") addBlock("note");
  else if (id === "reload") void loadPage();
}
</script>

<template>
  <div class="flex flex-col h-full min-h-0 dbn-canvas text-xs" @contextmenu.prevent="openPageMenu($event)">
    <div v-if="loading" class="flex-1 flex items-center justify-center dbn-muted">Loading page...</div>
    <div v-else-if="!page" class="flex-1 flex items-center justify-center dbn-muted">Page not found.</div>
    <template v-else>
      <div class="flex items-center justify-between px-4 py-2 border-b dbn-border dbn-panel flex-shrink-0">
        <div class="flex items-center gap-2">
          <CalendarClock v-if="diaryMode" class="w-4 h-4 dbn-text-warning flex-shrink-0" />
          <input
            v-model="page.title"
            :readonly="!!diaryMode"
            class="bg-transparent border border-transparent rounded px-2 py-1 text-sm font-semibold"
            :class="diaryMode ? 'font-mono cursor-default' : 'hover:border-slate-700 focus:border-indigo-500'"
            @blur="savePage"
          />
        </div>
        <div class="flex items-center gap-2">
          <button type="button" class="px-2.5 py-1 rounded border dbn-border inline-flex items-center gap-1" @click="addBlock('note')">
            <Plus class="w-3.5 h-3.5" /> Add Note
          </button>
          <button type="button" class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1" @click="addBlock('sql')">
            <Plus class="w-3.5 h-3.5" /> Add SQL Step
          </button>
        </div>
      </div>

      <div class="flex-1 overflow-y-auto p-4 space-y-4">
        <NotebookBlockCard
          v-for="(block, idx) in page.blocks"
          :key="block.id"
          :block="block"
          :page-id="page.id"
          :index="idx"
          :total-blocks="page.blocks.length"
          :connections="connections"
          @save="savePage"
          @move="moveBlock(idx, $event)"
          @delete="deleteBlock(idx)"
          @open-popup="popup = { open: true, ...$event }"
          @export-to-table="emit('export-to-table', $event)"
        />
      </div>
    </template>

    <NotebookSnapshotModal
      v-model:open="popup.open"
      :title="popup.title"
      :snapshot-id="popup.snapshotId"
      :live-snapshot="popup.liveSnapshot"
    />

    <AppContextMenu
      :open="pageMenu.open"
      :x="pageMenu.x"
      :y="pageMenu.y"
      :items="pageMenu.items"
      @close="pageMenu.open = false"
      @select="onSelectPageMenu"
    />
  </div>
</template>
