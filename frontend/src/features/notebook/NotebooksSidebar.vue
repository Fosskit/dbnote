<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { ChevronDown, ChevronRight } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction } from "@/composables/useConfirm";
import { api, type ConnectionConfig, type NotebookLibrary, type NotebookMeta } from "@/lib/api";

const props = defineProps<{
  connections: ConnectionConfig[];
  activePageId?: string | null;
}>();

const emit = defineEmits<{
  (e: "open-page", payload: { pageId: string; title: string; diaryMode: boolean }): void;
  (e: "page-deleted", pageId: string): void;
}>();

const library = ref<NotebookLibrary>({ notebooks: [], pages: [] });
const expandedNotebooks = reactive<Record<string, boolean>>({});
const showCreateNotebook = ref(false);
const newNotebookName = ref("");
const newNotebookDiaryMode = ref(false);
const search = ref("");
const listRef = ref<HTMLElement | null>(null);

watch(
  () => props.activePageId,
  () => {
    void nextTick(() => {
      listRef.value?.querySelector<HTMLElement>('[data-nav-active="true"]')?.scrollIntoView({ block: "nearest" });
    });
  },
);
const ctxMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  kind: "notebook" | "page" | null;
  notebook: NotebookMeta | null;
  page: { id: string; title: string; diaryMode: boolean } | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, kind: null, notebook: null, page: null, items: [] });

function openPanelMenu(ev: MouseEvent) {
  ctxMenu.kind = null;
  ctxMenu.notebook = null;
  ctxMenu.page = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "new-notebook", label: "New Notebook", icon: "folder-plus" },
    { id: "refresh-notebooks", label: "Refresh Notebooks", icon: "refresh" },
    { id: "div-panel", label: "", divider: true },
    { id: "expand-all", label: "Expand All", icon: "notebook" },
    { id: "collapse-all", label: "Collapse All", icon: "notebook" },
  ];
  ctxMenu.open = true;
}

function openNotebookMenu(ev: MouseEvent, nb: NotebookMeta) {
  ctxMenu.kind = "notebook";
  ctxMenu.notebook = nb;
  ctxMenu.page = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "new-page", label: nb.diaryMode ? "New Diary Entry (Now)" : "New Page", icon: "plus" },
    {
      id: "toggle-diary",
      label: nb.diaryMode ? "Switch to Standard Mode" : "Switch to Diary Mode",
      icon: nb.diaryMode ? "notebook" : "diary",
    },
    { id: "div", label: "", divider: true },
    { id: "delete-nb", label: "Delete Notebook", icon: "trash", danger: true },
  ];
  ctxMenu.open = true;
}

function openPageMenu(ev: MouseEvent, nb: NotebookMeta, pg: { id: string; title: string }) {
  ctxMenu.kind = "page";
  ctxMenu.notebook = nb;
  ctxMenu.page = { id: pg.id, title: pg.title, diaryMode: !!nb.diaryMode };
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "open-page", label: "Open Page", icon: "page" },
    { id: "div", label: "", divider: true },
    { id: "delete-page", label: "Delete Page", icon: "trash", danger: true },
  ];
  ctxMenu.open = true;
}

async function onSelectContext(id: string) {
  if (id === "new-notebook") {
    await createNotebook();
    return;
  }
  if (id === "refresh-notebooks") {
    await loadLibrary();
    return;
  }
  if (id === "expand-all") {
    for (const nb of library.value.notebooks) expandedNotebooks[nb.id] = true;
    return;
  }
  if (id === "collapse-all") {
    for (const nb of library.value.notebooks) expandedNotebooks[nb.id] = false;
    return;
  }
  if (id === "new-page" && ctxMenu.notebook) await createPage(ctxMenu.notebook);
  else if (id === "toggle-diary" && ctxMenu.notebook) await toggleNotebookDiaryMode(ctxMenu.notebook);
  else if (id === "delete-nb" && ctxMenu.notebook) await deleteNotebook(ctxMenu.notebook.id);
  else if (id === "open-page" && ctxMenu.page) {
    emit("open-page", { pageId: ctxMenu.page.id, title: ctxMenu.page.title, diaryMode: ctxMenu.page.diaryMode });
  } else if (id === "delete-page" && ctxMenu.page) {
    await deletePage(ctxMenu.page.id);
  }
}

const filteredNotebooks = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return library.value.notebooks;
  return library.value.notebooks.filter(
    (nb) =>
      nb.name.toLowerCase().includes(q) ||
      pagesFor(nb.id).some((p) => p.title.toLowerCase().includes(q)),
  );
});

function pagesFor(notebookId: string) {
  return library.value.pages.filter((p) => p.notebookId === notebookId);
}

function formatLocalTimestamp(date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

async function loadLibrary() {
  library.value = await api.loadNotebookLibrary();
  for (const nb of library.value.notebooks) {
    if (expandedNotebooks[nb.id] === undefined) {
      expandedNotebooks[nb.id] = true;
    }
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
  showCreateNotebook.value = false;
  library.value.notebooks.push(nb);
  expandedNotebooks[nb.id] = true;
  await createPage(nb, nb.diaryMode ? formatLocalTimestamp() : "Page 1");
}

async function toggleNotebookDiaryMode(nb: NotebookMeta) {
  const updated = await api.saveNotebook({
    ...nb,
    diaryMode: !nb.diaryMode,
    updatedAt: new Date().toISOString(),
  });
  library.value.notebooks = library.value.notebooks.map((n) => (n.id === updated.id ? updated : n));
}

async function deleteNotebook(id: string) {
  const nb = library.value.notebooks.find((n) => n.id === id);
  const ok = await confirmAction({
    title: "Delete Notebook",
    message: `Delete notebook "${nb?.name ?? id}" and all its pages? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  const pagesToDelete = pagesFor(id).map((p) => p.id);
  await api.deleteNotebook(id);
  for (const pid of pagesToDelete) emit("page-deleted", pid);
  await loadLibrary();
}

async function createPage(nb: NotebookMeta, defaultTitle?: string) {
  const ts = new Date().toISOString();
  const existingCount = pagesFor(nb.id).length;
  const resolvedTitle =
    defaultTitle || (nb.diaryMode ? formatLocalTimestamp() : `Page ${existingCount + 1}`);
  const page = await api.saveNotebookPage({
    id: crypto.randomUUID(),
    notebookId: nb.id,
    title: resolvedTitle,
    orderIndex: existingCount,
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
  expandedNotebooks[nb.id] = true;
  await loadLibrary();
  emit("open-page", { pageId: page.id, title: page.title, diaryMode: !!nb.diaryMode });
}

async function deletePage(id: string) {
  const pg = library.value.pages.find((p) => p.id === id);
  const ok = await confirmAction({
    title: "Delete Page",
    message: `Delete page "${pg?.title ?? id}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  await api.deleteNotebookPage(id);
  emit("page-deleted", id);
  await loadLibrary();
}

onMounted(() => {
  void loadLibrary().catch(() => undefined);
});

function toggleCreateNotebook() {
  showCreateNotebook.value = !showCreateNotebook.value;
}

defineExpose({ refresh: loadLibrary, toggleCreateNotebook });
</script>

<template>
  <div class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <div class="p-2 border-b dbn-border space-y-2 flex-shrink-0">
      <div v-if="showCreateNotebook" class="space-y-1.5 p-2 rounded border dbn-border dbn-elevated">
        <div class="flex items-center gap-1">
          <input
            v-model="newNotebookName"
            class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
            placeholder="Notebook name..."
            @keydown.enter.prevent="createNotebook"
          />
          <button type="button" class="px-2 py-1 rounded dbn-accent-btn" @click="createNotebook">
            Add
          </button>
        </div>
        <AppCheckbox v-model="newNotebookDiaryMode" label="Diary mode (date/time)" />
      </div>

      <div class="relative">
        <AppIcon name="search" size-class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
        <input
          v-model="search"
          class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
          placeholder="Filter notebooks..."
        />
      </div>
    </div>

    <!-- Collapsible Tree: Notebook -> Pages / Diary Entries -->
    <div
      ref="listRef"
      tabindex="0"
      class="flex-1 overflow-y-auto p-1.5 space-y-1 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
      @keydown="handleListKeydown($event, listRef)"
      @contextmenu.prevent="openPanelMenu($event)"
    >
      <div v-for="nb in filteredNotebooks" :key="nb.id" class="space-y-0.5">
        <div
          data-nav-item
          tabindex="-1"
          class="group flex items-center justify-between px-1.5 py-1 rounded hover:opacity-85 cursor-pointer"
          @click="expandedNotebooks[nb.id] = !(expandedNotebooks[nb.id] ?? true)"
          @contextmenu.prevent.stop="openNotebookMenu($event, nb)"
        >
          <span class="flex items-center gap-1.5 font-medium truncate">
            <ChevronDown v-if="expandedNotebooks[nb.id] ?? true" class="w-3.5 h-3.5 dbn-muted" />
            <ChevronRight v-else class="w-3.5 h-3.5 dbn-muted" />
            <AppIcon
              :name="nb.diaryMode ? 'diary' : 'notebook'"
              size-class="w-3.5 h-3.5 flex-shrink-0"
              :class="nb.diaryMode ? 'dbn-text-warning' : 'dbn-text-indigo'"
            />
            <span class="truncate">{{ nb.name }}</span>
          </span>

          <span class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 flex items-center gap-0.5">
            <button
              type="button"
              class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:opacity-100"
              :title="nb.diaryMode ? 'New Diary Entry (Now)' : 'New Page'"
              @click.stop="createPage(nb)"
            >
              <AppIcon name="plus" size-class="w-3 h-3" />
            </button>
            <button
              type="button"
              class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:opacity-100"
              :title="nb.diaryMode ? 'Switch to Standard Mode' : 'Switch to Diary Mode'"
              @click.stop="toggleNotebookDiaryMode(nb)"
            >
              <AppIcon :name="nb.diaryMode ? 'notebook' : 'diary'" size-class="w-3 h-3" />
            </button>
            <button
              type="button"
              class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:text-[var(--dbn-danger)]"
              title="Delete notebook"
              @click.stop="deleteNotebook(nb.id)"
            >
              <AppIcon name="trash" size-class="w-3 h-3" />
            </button>
          </span>
        </div>

        <div v-if="expandedNotebooks[nb.id] ?? true" class="pl-4 space-y-0.5">
          <div
            v-for="pg in pagesFor(nb.id)"
            :key="pg.id"
            role="button"
            data-nav-item
            tabindex="-1"
            :data-nav-active="activePageId === pg.id ? 'true' : undefined"
            class="group flex items-center justify-between px-2 py-1 rounded border border-transparent cursor-pointer"
            :class="activePageId === pg.id ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
            @click="emit('open-page', { pageId: pg.id, title: pg.title, diaryMode: !!nb.diaryMode })"
            @contextmenu.prevent.stop="openPageMenu($event, nb, pg)"
          >
            <span class="flex items-center gap-1.5 truncate">
              <AppIcon
                name="page"
                size-class="w-3.5 h-3.5 flex-shrink-0"
                :class="nb.diaryMode ? 'dbn-text-warning' : 'dbn-muted'"
              />
              <span class="truncate" :class="nb.diaryMode ? 'font-mono text-[11px]' : ''">{{ pg.title }}</span>
            </span>
            <button
              type="button"
              class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
              title="Delete page"
              @click.stop="deletePage(pg.id)"
            >
              <AppIcon name="trash" size-class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="filteredNotebooks.length === 0" class="dbn-muted p-3 text-center">
        Click the folder+ icon above to create a notebook.
      </div>
    </div>

    <AppContextMenu
      :open="ctxMenu.open"
      :x="ctxMenu.x"
      :y="ctxMenu.y"
      :items="ctxMenu.items"
      @close="ctxMenu.open = false"
      @select="onSelectContext"
    />
  </div>
</template>
