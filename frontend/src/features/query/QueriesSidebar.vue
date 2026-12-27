<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";
import { ChevronDown, ChevronRight } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction } from "@/composables/useConfirm";
import type { ConnectionConfig, SavedQuery } from "@/lib/api";

const props = defineProps<{
  queries: SavedQuery[];
  connections: ConnectionConfig[];
  activeQueryId?: string | null;
}>();

const emit = defineEmits<{
  (e: "open-query", query: SavedQuery): void;
  (e: "new-query"): void;
  (e: "delete-query", id: string): void;
}>();

const search = ref("");
const listRef = ref<HTMLElement | null>(null);
const expandedGroups = reactive<Record<string, boolean>>({});

watch(
  () => props.activeQueryId,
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
  query: SavedQuery | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, query: null, items: [] });

function openPanelMenu(ev: MouseEvent) {
  ctxMenu.query = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [
    { id: "new-query", label: "New Query", icon: "plus" },
    { id: "div-panel", label: "", divider: true },
    { id: "expand-all", label: "Expand All", icon: "folder" },
    { id: "collapse-all", label: "Collapse All", icon: "folder" },
  ];
  if (search.value.trim()) {
    items.push({ id: "clear-search", label: "Clear Search", icon: "filter" });
  }
  ctxMenu.items = items;
  ctxMenu.open = true;
}

function openGroupMenu(ev: MouseEvent) {
  ctxMenu.query = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [{ id: "new-query", label: "New Query", icon: "plus" }];
  ctxMenu.open = true;
}

function openQueryMenu(ev: MouseEvent, q: SavedQuery) {
  ctxMenu.query = q;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "open", label: "Open Query", icon: "query" },
    { id: "copy-sql", label: "Copy SQL", icon: "copy" },
    { id: "copy-title", label: "Copy Title", icon: "copy" },
    { id: "div", label: "", divider: true },
    { id: "delete", label: "Delete Query", icon: "trash", danger: true },
  ];
  ctxMenu.open = true;
}

async function requestDeleteQuery(q: SavedQuery) {
  const ok = await confirmAction({
    title: "Delete Saved Query",
    message: `Delete query "${q.title}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  emit("delete-query", q.id);
}

async function onSelectContext(id: string) {
  if (id === "new-query") {
    emit("new-query");
    return;
  }
  if (id === "expand-all") {
    for (const grp of groupedQueries.value) expandedGroups[grp.key] = true;
    return;
  }
  if (id === "collapse-all") {
    for (const grp of groupedQueries.value) expandedGroups[grp.key] = false;
    return;
  }
  if (id === "clear-search") {
    search.value = "";
    return;
  }
  const q = ctxMenu.query;
  if (!q) return;
  if (id === "open") emit("open-query", q);
  else if (id === "copy-sql") await navigator.clipboard?.writeText(q.sql).catch(() => undefined);
  else if (id === "copy-title") await navigator.clipboard?.writeText(q.title).catch(() => undefined);
  else if (id === "delete") await requestDeleteQuery(q);
}

const filteredQueries = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return props.queries;
  return props.queries.filter(
    (item) => item.title.toLowerCase().includes(q) || item.sql.toLowerCase().includes(q),
  );
});

const groupedQueries = computed(() => {
  const groups = new Map<string, { key: string; label: string; isConnection: boolean; items: SavedQuery[] }>();
  for (const q of filteredQueries.value) {
    const conn = q.connectionId ? props.connections.find((c) => c.id === q.connectionId) : null;
    const key = conn ? conn.id : "__general__";
    if (!groups.has(key)) {
      groups.set(key, {
        key,
        label: conn ? conn.name : "General",
        isConnection: !!conn,
        items: [],
      });
    }
    groups.get(key)!.items.push(q);
  }
  return Array.from(groups.values());
});
</script>

<template>
  <aside class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <div class="p-2 border-b dbn-border flex-shrink-0">
      <div class="relative">
        <AppIcon name="search" size-class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
        <input
          v-model="search"
          class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
          placeholder="Search queries..."
        />
      </div>
    </div>

    <!-- Tree View Grouped by Connection -->
    <div
      ref="listRef"
      tabindex="0"
      class="flex-1 overflow-y-auto p-1.5 space-y-1 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
      @keydown="handleListKeydown($event, listRef)"
      @contextmenu.prevent="openPanelMenu($event)"
    >
      <div v-for="grp in groupedQueries" :key="grp.key" class="space-y-0.5">
        <div
          data-nav-item
          tabindex="-1"
          class="flex items-center justify-between px-1.5 py-1 rounded hover:opacity-85 cursor-pointer"
          @click="expandedGroups[grp.key] = !(expandedGroups[grp.key] ?? true)"
          @contextmenu.prevent.stop="openGroupMenu($event)"
        >
          <span class="flex items-center gap-1.5 font-medium truncate">
            <ChevronDown v-if="expandedGroups[grp.key] ?? true" class="w-3.5 h-3.5 dbn-muted" />
            <ChevronRight v-else class="w-3.5 h-3.5 dbn-muted" />
            <AppIcon
              :name="grp.isConnection ? 'server' : 'folder'"
              size-class="w-3.5 h-3.5 flex-shrink-0"
              :class="grp.isConnection ? 'dbn-text-info' : 'dbn-text-warning'"
            />
            <span class="truncate">{{ grp.label }}</span>
          </span>
          <span class="text-[11px] dbn-muted px-1">{{ grp.items.length }}</span>
        </div>

        <div v-if="expandedGroups[grp.key] ?? true" class="pl-4 space-y-0.5">
          <div
            v-for="q in grp.items"
            :key="q.id"
            role="button"
            data-nav-item
            tabindex="-1"
            :data-nav-active="activeQueryId === q.id ? 'true' : undefined"
            class="group flex items-center justify-between gap-1.5 px-2 py-1 rounded border border-transparent cursor-pointer"
            :class="activeQueryId === q.id ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
            @click="emit('open-query', q)"
            @contextmenu.prevent.stop="openQueryMenu($event, q)"
          >
            <span class="flex items-center gap-1.5 min-w-0">
              <AppIcon name="query" size-class="w-3.5 h-3.5 dbn-text-info flex-shrink-0" />
              <span class="truncate">{{ q.title }}</span>
            </span>
            <button
              type="button"
              class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
              title="Delete query"
              @click.stop="requestDeleteQuery(q)"
            >
              <AppIcon name="trash" size-class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="filteredQueries.length === 0" class="dbn-muted p-3 text-center">
        Click <strong>+</strong> to create a query.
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
