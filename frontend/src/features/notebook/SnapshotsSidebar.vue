<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ChevronDown, ChevronRight } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction } from "@/composables/useConfirm";
import { api, type SnapshotSummary } from "@/lib/api";

const emit = defineEmits<{
  (e: "open-snapshot", payload: { snapshot: SnapshotSummary; tab?: "data" | "group" | "chart" | "compare" | "stats" }): void;
}>();

const snapshots = ref<SnapshotSummary[]>([]);
const loading = ref(false);
const search = ref("");
const listRef = ref<HTMLElement | null>(null);
const expandedGroups = reactive<Record<string, boolean>>({});

const ctxMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  snapshot: SnapshotSummary | null;
  groupName: string | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, snapshot: null, groupName: null, items: [] });

async function loadSnapshots() {
  loading.value = true;
  try {
    snapshots.value = await api.listSnapshots();
  } finally {
    loading.value = false;
  }
}

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return snapshots.value;
  return snapshots.value.filter(
    (s) =>
      s.notebookName.toLowerCase().includes(q) ||
      s.pageTitle.toLowerCase().includes(q) ||
      s.blockTitle.toLowerCase().includes(q) ||
      s.sql.toLowerCase().includes(q),
  );
});

const grouped = computed(() => {
  const map = new Map<string, SnapshotSummary[]>();
  for (const s of filtered.value) {
    const key = s.notebookName || "Notebook";
    if (!map.has(key)) map.set(key, []);
    map.get(key)!.push(s);
  }
  return Array.from(map.entries()).map(([name, items]) => ({ name, items }));
});

function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

function openPanelMenu(ev: MouseEvent) {
  ctxMenu.snapshot = null;
  ctxMenu.groupName = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "refresh", label: "Refresh Snapshots", icon: "refresh" },
    { id: "div-panel", label: "", divider: true },
    { id: "expand-all", label: "Expand All", icon: "notebook" },
    { id: "collapse-all", label: "Collapse All", icon: "notebook" },
  ];
  ctxMenu.open = true;
}

function openGroupMenu(ev: MouseEvent, groupName: string) {
  ctxMenu.snapshot = null;
  ctxMenu.groupName = groupName;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  const isExpanded = expandedGroups[groupName] ?? true;
  ctxMenu.items = [
    { id: "toggle-group", label: isExpanded ? "Collapse Group" : "Expand Group", icon: "notebook" },
    { id: "refresh", label: "Refresh Snapshots", icon: "refresh" },
  ];
  ctxMenu.open = true;
}

function openMenu(ev: MouseEvent, s: SnapshotSummary) {
  ctxMenu.snapshot = s;
  ctxMenu.groupName = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "open-data", label: "Analyze Snapshot", icon: "camera" },
    { id: "open-group", label: "Group & Aggregate", icon: "columns" },
    { id: "open-chart", label: "Open Charts", icon: "activity" },
    { id: "open-compare", label: "Compare With Another...", icon: "filter" },
    { id: "div-copy", label: "", divider: true },
    { id: "copy-sql", label: "Copy SQL", icon: "copy" },
    { id: "div", label: "", divider: true },
    { id: "delete", label: "Delete Snapshot", icon: "trash", danger: true },
  ];
  ctxMenu.open = true;
}

async function onSelectContext(id: string) {
  if (id === "refresh") {
    await loadSnapshots();
    return;
  }
  if (id === "expand-all") {
    for (const g of grouped.value) expandedGroups[g.name] = true;
    return;
  }
  if (id === "collapse-all") {
    for (const g of grouped.value) expandedGroups[g.name] = false;
    return;
  }
  if (id === "toggle-group" && ctxMenu.groupName) {
    expandedGroups[ctxMenu.groupName] = !(expandedGroups[ctxMenu.groupName] ?? true);
    return;
  }
  const s = ctxMenu.snapshot;
  if (!s) return;
  if (id === "open-data") emit("open-snapshot", { snapshot: s, tab: "data" });
  else if (id === "open-group") emit("open-snapshot", { snapshot: s, tab: "group" });
  else if (id === "open-chart") emit("open-snapshot", { snapshot: s, tab: "chart" });
  else if (id === "open-compare") emit("open-snapshot", { snapshot: s, tab: "compare" });
  else if (id === "copy-sql") await navigator.clipboard?.writeText(s.sql).catch(() => undefined);
  else if (id === "delete") await deleteSnap(s.id);
}

async function deleteSnap(id: string) {
  const s = snapshots.value.find((item) => item.id === id);
  const label = s ? `${s.pageTitle} · ${s.blockTitle}` : id;
  const ok = await confirmAction({
    title: "Delete Snapshot",
    message: `Delete snapshot "${label}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  await api.deleteSnapshot(id);
  await loadSnapshots();
}

onMounted(() => {
  void loadSnapshots().catch(() => undefined);
});

defineExpose({ refresh: loadSnapshots });
</script>

<template>
  <aside class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <div class="p-2 border-b dbn-border flex-shrink-0">
      <div class="relative">
        <AppIcon name="search" size-class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
        <input
          v-model="search"
          class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
          placeholder="Search snapshots..."
        />
      </div>
    </div>

    <div
      ref="listRef"
      tabindex="0"
      class="flex-1 overflow-y-auto p-1.5 space-y-1 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
      @keydown="handleListKeydown($event, listRef)"
      @contextmenu.prevent="openPanelMenu($event)"
    >
      <div v-if="loading && snapshots.length === 0" class="dbn-muted p-3 text-center">
        Loading snapshots...
      </div>

      <div v-for="grp in grouped" :key="grp.name" class="space-y-0.5">
        <div
          data-nav-item
          tabindex="-1"
          class="flex items-center justify-between px-1.5 py-1 rounded hover:opacity-85 cursor-pointer"
          @click="expandedGroups[grp.name] = !(expandedGroups[grp.name] ?? true)"
          @contextmenu.prevent.stop="openGroupMenu($event, grp.name)"
        >
          <span class="flex items-center gap-1.5 font-medium truncate">
            <ChevronDown v-if="expandedGroups[grp.name] ?? true" class="w-3.5 h-3.5 dbn-muted" />
            <ChevronRight v-else class="w-3.5 h-3.5 dbn-muted" />
            <AppIcon name="notebook" size-class="w-3.5 h-3.5 dbn-text-indigo flex-shrink-0" />
            <span class="truncate">{{ grp.name }}</span>
          </span>
          <span class="text-[11px] dbn-muted px-1">{{ grp.items.length }}</span>
        </div>

        <div v-if="expandedGroups[grp.name] ?? true" class="pl-4 space-y-0.5">
          <div
            v-for="s in grp.items"
            :key="s.id"
            data-nav-item
            tabindex="-1"
            class="group flex items-start justify-between gap-1.5 px-2 py-1.5 rounded border border-transparent hover:opacity-90 cursor-pointer"
            @click="emit('open-snapshot', { snapshot: s, tab: 'data' })"
            @contextmenu.prevent.stop="openMenu($event, s)"
          >
            <div class="flex items-start gap-1.5 min-w-0">
              <AppIcon name="camera" size-class="w-3.5 h-3.5 dbn-text-success flex-shrink-0 mt-0.5" />
              <div class="min-w-0">
                <div class="font-medium truncate">{{ s.pageTitle }} · {{ s.blockTitle }}</div>
                <div class="text-[11px] dbn-muted truncate">
                  {{ s.totalRows.toLocaleString() }} rows · {{ s.columns.length }} cols · {{ formatTime(s.createdAt) }}
                </div>
              </div>
            </div>
            <button
              type="button"
              class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
              title="Delete Snapshot"
              @click.stop="deleteSnap(s.id)"
            >
              <AppIcon name="trash" size-class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="!loading && filtered.length === 0" class="dbn-muted p-3 text-center">
        No snapshots yet. Run a Notebook SQL block and click <strong>Snapshot JSON</strong>.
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
  </aside>
</template>
