<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { BookOpen, CalendarClock, FilePlus2, FileText, FolderPlus, Plus, Trash2 } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import { api, type ConnectionConfig, type NotebookLibrary, type NotebookMeta, type NotebookPage, type NotebookSnapshot } from "@/lib/api";
import NotebookBlockCard from "./NotebookBlockCard.vue";
import NotebookSnapshotModal from "./NotebookSnapshotModal.vue";

const props = defineProps<{
  connections: ConnectionConfig[];
}>();

const library = ref<NotebookLibrary>({ notebooks: [], pages: [] });
const activeNotebookId = ref<string | null>(null);
const activePage = ref<NotebookPage | null>(null);
const newNotebookName = ref("");
const newNotebookDiaryMode = ref(false);
const newPageTitle = ref("");
const popup = ref<{ open: boolean; title: string; snapshotId?: string | null; liveSnapshot?: NotebookSnapshot | null }>({
  open: false,
  title: "",
});

const activeNotebook = computed<NotebookMeta | null>(
  () => library.value.notebooks.find((n) => n.id === activeNotebookId.value) ?? null,
);

const pagesForNotebook = computed(() =>
  activeNotebookId.value ? library.value.pages.filter((p) => p.notebookId === activeNotebookId.value) : [],
);

function formatLocalTimestamp(date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

async function loadLibrary() {
  library.value = await api.loadNotebookLibrary();
  if (!activeNotebookId.value && library.value.notebooks.length > 0) {
    activeNotebookId.value = library.value.notebooks[0].id;
  }
  if (!activePage.value && activeNotebookId.value) {
    const first = library.value.pages.find((p) => p.notebookId === activeNotebookId.value);
    if (first) await selectPage(first.id);
  }
}

async function createNotebook() {
  const ts = new Date().toISOString();
  const nb = await api.saveNotebook({
    id: crypto.randomUUID(),
    name: newNotebookName.value.trim() || `Notebook ${library.value.notebooks.length + 1}`,
    description: "",
    diaryMode: newNotebookDiaryMode.value,
    defaultConnectionId: props.connections[0]?.id ?? null,
    orderIndex: library.value.notebooks.length,
    createdAt: ts,
    updatedAt: ts,
  });
  newNotebookName.value = "";
  library.value.notebooks.push(nb);
  activeNotebookId.value = nb.id;
  await createPage(nb.diaryMode ? formatLocalTimestamp() : "Page 1");
}

async function toggleActiveNotebookDiaryMode() {
  if (!activeNotebook.value) return;
  const updated = await api.saveNotebook({
    ...activeNotebook.value,
    diaryMode: !activeNotebook.value.diaryMode,
    updatedAt: new Date().toISOString(),
  });
  library.value.notebooks = library.value.notebooks.map((n) => (n.id === updated.id ? updated : n));
}

async function deleteNotebook(id: string) {
  await api.deleteNotebook(id);
  activePage.value = null;
  activeNotebookId.value = null;
  await loadLibrary();
}

async function createPage(defaultTitle?: string) {
  if (!activeNotebookId.value) return;
  const ts = new Date().toISOString();
  const isDiary = !!activeNotebook.value?.diaryMode;
  const resolvedTitle =
    defaultTitle ||
    (isDiary ? formatLocalTimestamp() : newPageTitle.value.trim() || `Page ${pagesForNotebook.value.length + 1}`);
  const page = await api.saveNotebookPage({
    id: crypto.randomUUID(),
    notebookId: activeNotebookId.value,
    title: resolvedTitle,
    orderIndex: pagesForNotebook.value.length,
    blocks: [
      {
        id: crypto.randomUUID(),
        kind: "sql",
        title: "Step 1",
        sql: "SELECT 1;",
        notes: "",
        connectionId: props.connections[0]?.id ?? null,
        orderIndex: 0,
        createdAt: ts,
        updatedAt: ts,
      },
    ],
    createdAt: ts,
    updatedAt: ts,
  });
  newPageTitle.value = "";
  await loadLibrary();
  await selectPage(page.id);
}

function selectNotebook(id: string) {
  activeNotebookId.value = id;
  const first = library.value.pages.find((p) => p.notebookId === id);
  if (first) void selectPage(first.id);
  else activePage.value = null;
}

async function selectPage(id: string) {
  activePage.value = await api.loadNotebookPage(id);
}

async function saveActivePage() {
  if (!activePage.value) return;
  activePage.value.updatedAt = new Date().toISOString();
  activePage.value.blocks = activePage.value.blocks.map((b, idx) => ({ ...b, orderIndex: idx }));
  activePage.value = await api.saveNotebookPage(activePage.value);
}

async function deletePage(id: string) {
  await api.deleteNotebookPage(id);
  if (activePage.value?.id === id) activePage.value = null;
  await loadLibrary();
}

function addBlock(kind: "sql" | "note") {
  if (!activePage.value) return;
  const ts = new Date().toISOString();
  const prev = activePage.value.blocks[activePage.value.blocks.length - 1];
  activePage.value.blocks.push({
    id: crypto.randomUUID(),
    kind,
    title: kind === "sql" ? `Step ${activePage.value.blocks.length + 1}` : "Note",
    sql: "",
    notes: "",
    connectionId: prev?.connectionId ?? props.connections[0]?.id ?? null,
    database: prev?.database ?? null,
    orderIndex: activePage.value.blocks.length,
    createdAt: ts,
    updatedAt: ts,
  });
  void saveActivePage();
}

function moveBlock(idx: number, dir: -1 | 1) {
  if (!activePage.value) return;
  const next = idx + dir;
  if (next < 0 || next >= activePage.value.blocks.length) return;
  const [item] = activePage.value.blocks.splice(idx, 1);
  activePage.value.blocks.splice(next, 0, item);
  void saveActivePage();
}

async function deleteBlock(idx: number) {
  if (!activePage.value) return;
  const [removed] = activePage.value.blocks.splice(idx, 1);
  if (removed?.snapshot) await api.deleteSnapshot(removed.snapshot.id).catch(() => undefined);
  await saveActivePage();
}

onMounted(() => {
  void loadLibrary().catch(() => undefined);
});
</script>

<template>
  <div class="flex h-full min-h-0 dbn-canvas text-xs">
    <!-- Notebooks & Pages Sidebar -->
    <aside class="w-60 border-r dbn-border flex flex-col dbn-panel">
      <div class="p-2.5 border-b dbn-border space-y-2">
        <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px] flex items-center gap-1.5">
          <BookOpen class="w-3.5 h-3.5" /> Notebooks
        </div>
        <div class="flex items-center gap-1">
          <input
            v-model="newNotebookName"
            class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
            placeholder="New notebook..."
            @keydown.enter.prevent="createNotebook"
          />
          <button type="button" class="p-1.5 rounded dbn-elevated border dbn-border" @click="createNotebook">
            <FolderPlus class="w-3.5 h-3.5" />
          </button>
        </div>
        <AppCheckbox v-model="newNotebookDiaryMode" label="Diary mode (date/time pages)" />
      </div>

      <div class="max-h-44 overflow-y-auto border-b dbn-border p-1.5 space-y-0.5">
        <div
          v-for="nb in library.notebooks"
          :key="nb.id"
          role="button"
          class="group flex items-center justify-between px-2 py-1.5 rounded border border-transparent"
          :class="activeNotebookId === nb.id ? 'dbn-accent-active font-medium' : 'hover:opacity-80'"
          @click="selectNotebook(nb.id)"
        >
          <span class="flex items-center gap-1.5 truncate">
            <CalendarClock v-if="nb.diaryMode" class="w-3.5 h-3.5 text-amber-400 flex-shrink-0" />
            <span class="truncate">{{ nb.name }}</span>
          </span>
          <button type="button" class="opacity-0 group-hover:opacity-100 hover:text-rose-400" @click.stop="deleteNotebook(nb.id)">
            <Trash2 class="w-3 h-3" />
          </button>
        </div>
      </div>

      <div class="p-2.5 border-b dbn-border space-y-2">
        <div class="flex items-center justify-between">
          <span class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">
            {{ activeNotebook?.diaryMode ? "Diary Entries" : "Pages" }}
          </span>
          <button
            v-if="activeNotebook"
            type="button"
            class="text-[10px] px-1.5 py-0.5 rounded border dbn-border inline-flex items-center gap-1"
            :class="activeNotebook.diaryMode ? 'text-amber-400 border-amber-500/40' : 'dbn-muted'"
            title="Toggle Diary Mode for this notebook"
            @click="toggleActiveNotebookDiaryMode"
          >
            <CalendarClock class="w-3 h-3" />
            {{ activeNotebook.diaryMode ? "Diary" : "Standard" }}
          </button>
        </div>

        <div v-if="activeNotebook?.diaryMode" class="flex">
          <button
            type="button"
            class="w-full py-1.5 rounded dbn-accent-btn font-medium inline-flex items-center justify-center gap-1.5"
            @click="createPage()"
          >
            <CalendarClock class="w-3.5 h-3.5" /> New Entry (Now)
          </button>
        </div>
        <div v-else class="flex items-center gap-1">
          <input
            v-model="newPageTitle"
            :disabled="!activeNotebookId"
            class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
            placeholder="New page..."
            @keydown.enter.prevent="createPage()"
          />
          <button
            type="button"
            :disabled="!activeNotebookId"
            class="p-1.5 rounded dbn-elevated border dbn-border disabled:opacity-40"
            @click="createPage()"
          >
            <FilePlus2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <div class="flex-1 overflow-y-auto p-1.5 space-y-0.5">
        <div
          v-for="pg in pagesForNotebook"
          :key="pg.id"
          role="button"
          class="group flex items-center justify-between px-2 py-1.5 rounded border border-transparent"
          :class="activePage?.id === pg.id ? 'dbn-accent-active font-medium' : 'hover:opacity-80'"
          @click="selectPage(pg.id)"
        >
          <span class="flex items-center gap-1.5 truncate">
            <CalendarClock v-if="activeNotebook?.diaryMode" class="w-3.5 h-3.5 text-amber-400 flex-shrink-0" />
            <FileText v-else class="w-3.5 h-3.5 dbn-muted flex-shrink-0" />
            <span class="truncate font-mono text-[11px]">{{ pg.title }}</span>
          </span>
          <button type="button" class="opacity-0 group-hover:opacity-100 hover:text-rose-400" @click.stop="deletePage(pg.id)">
            <Trash2 class="w-3 h-3" />
          </button>
        </div>
      </div>
    </aside>

    <!-- Main Page Canvas -->
    <section class="flex-1 min-w-0 flex flex-col">
      <div v-if="!activePage" class="flex-1 flex flex-col items-center justify-center gap-3 dbn-muted">
        <BookOpen class="w-10 h-10 opacity-40" />
        <div>Create a Notebook (or Diary) to organize multi-step SQL queries and JSON snapshots.</div>
        <button type="button" class="px-3 py-1.5 rounded dbn-accent-btn" @click="createNotebook">
          New Notebook
        </button>
      </div>

      <template v-else>
        <div class="flex items-center justify-between px-4 py-2 border-b dbn-border dbn-panel">
          <div class="flex items-center gap-2">
            <CalendarClock v-if="activeNotebook?.diaryMode" class="w-4 h-4 text-amber-400 flex-shrink-0" />
            <input
              v-model="activePage.title"
              :readonly="!!activeNotebook?.diaryMode"
              class="bg-transparent border border-transparent rounded px-2 py-1 text-sm font-semibold"
              :class="activeNotebook?.diaryMode ? 'font-mono cursor-default' : 'hover:border-slate-700 focus:border-indigo-500'"
              @blur="saveActivePage"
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
            v-for="(block, idx) in activePage.blocks"
            :key="block.id"
            :block="block"
            :page-id="activePage.id"
            :index="idx"
            :total-blocks="activePage.blocks.length"
            :connections="connections"
            @save="saveActivePage"
            @move="moveBlock(idx, $event)"
            @delete="deleteBlock(idx)"
            @open-popup="popup = { open: true, ...$event }"
          />
        </div>
      </template>
    </section>

    <NotebookSnapshotModal
      v-model:open="popup.open"
      :title="popup.title"
      :snapshot-id="popup.snapshotId"
      :live-snapshot="popup.liveSnapshot"
    />
  </div>
</template>
