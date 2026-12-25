<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { Search, X } from "lucide-vue-next";
import AppIcon, { type AppIconName } from "@/components/ui/AppIcon.vue";
import AppModal from "@/components/ui/AppModal.vue";
import {
  api,
  type ConnectionConfig,
  type ContentSearchMatch,
  type NotebookLibrary,
  type SavedQuery,
  type SqlFileNode,
} from "@/lib/api";
import { useSchemaCache } from "@/features/editor/useSchemaCache";

export type QuickSearchMode = "table" | "query" | "notebook" | "file" | "content";

interface SearchResultItem {
  key: string;
  title: string;
  subtitle: string;
  badge?: string;
  icon: AppIconName;
  payload: unknown;
}

const props = defineProps<{
  open: boolean;
  mode: QuickSearchMode;
  connections: ConnectionConfig[];
  queries: SavedQuery[];
  activeConnectionId?: string;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "update:mode", mode: QuickSearchMode): void;
  (e: "open-table", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "open-query", query: SavedQuery): void;
  (e: "open-page", payload: { pageId: string; title: string; diaryMode: boolean }): void;
  (e: "open-file", payload: { path: string; content: string }): void;
}>();

const { getCached } = useSchemaCache();

const inputRef = ref<HTMLInputElement | null>(null);
const resultsContainerRef = ref<HTMLElement | null>(null);
const itemRefs = new Map<number, HTMLElement>();
const queryText = ref("");
const selectedIndex = ref(0);

function setItemRef(idx: number, el: unknown) {
  if (el instanceof HTMLElement) {
    itemRefs.set(idx, el);
  } else {
    itemRefs.delete(idx);
  }
}

function scrollSelectedIntoView() {
  void nextTick(() => {
    itemRefs.get(selectedIndex.value)?.scrollIntoView({ block: "nearest" });
  });
}

const notebookLibrary = ref<NotebookLibrary>({ notebooks: [], pages: [] });
const sqlFileList = ref<Array<{ name: string; path: string }>>([]);
const contentMatches = ref<ContentSearchMatch[]>([]);
const loadingContent = ref(false);
let contentTimer: ReturnType<typeof setTimeout> | null = null;

function flattenFiles(nodes: SqlFileNode[]): Array<{ name: string; path: string }> {
  const out: Array<{ name: string; path: string }> = [];
  for (const n of nodes) {
    if (n.isDir) {
      out.push(...flattenFiles(n.children));
    } else {
      out.push({ name: n.name, path: n.path });
    }
  }
  return out;
}

async function preloadModeData(mode: QuickSearchMode) {
  if (mode === "notebook") {
    try {
      notebookLibrary.value = await api.loadNotebookLibrary();
    } catch {
      // ignore
    }
  } else if (mode === "file") {
    try {
      const tree = await api.listSqlFiles();
      sqlFileList.value = flattenFiles(tree);
    } catch {
      // ignore
    }
  }
}

watch(
  () => [props.open, props.mode] as const,
  ([isOpen, mode]) => {
    if (!isOpen) return;
    selectedIndex.value = 0;
    void preloadModeData(mode);
    void nextTick(() => {
      if (resultsContainerRef.value) resultsContainerRef.value.scrollTop = 0;
      const focusInput = () => {
        inputRef.value?.focus();
        inputRef.value?.select();
      };
      focusInput();
      if (document.activeElement !== inputRef.value) {
        requestAnimationFrame(focusInput);
      }
    });
  },
  { immediate: true },
);

watch(
  () => [queryText.value, props.mode, props.open] as const,
  ([q, mode, isOpen]) => {
    selectedIndex.value = 0;
    if (isOpen) {
      void nextTick(() => {
        if (resultsContainerRef.value) resultsContainerRef.value.scrollTop = 0;
      });
    }
    if (!isOpen || mode !== "content") return;
    if (contentTimer) clearTimeout(contentTimer);
    if (!q.trim()) {
      contentMatches.value = [];
      return;
    }
    loadingContent.value = true;
    contentTimer = setTimeout(async () => {
      try {
        contentMatches.value = await api.searchContent(q.trim());
      } catch {
        contentMatches.value = [];
      } finally {
        loadingContent.value = false;
      }
    }, 180);
  },
);

const items = computed<SearchResultItem[]>(() => {
  const needle = queryText.value.trim().toLowerCase();

  if (props.mode === "table") {
    const out: SearchResultItem[] = [];
    for (const conn of props.connections) {
      if (conn.driver === "redis") continue;
      const schema = getCached(conn.id);
      if (!schema) continue;
      for (const [db, tables] of Object.entries(schema.tablesByDatabase)) {
        for (const tbl of tables) {
          const full = `${db}.${tbl}`;
          if (!needle || tbl.toLowerCase().includes(needle) || full.toLowerCase().includes(needle)) {
            out.push({
              key: `${conn.id}:${db}:${tbl}`,
              title: tbl,
              subtitle: `${conn.name} · ${db}`,
              badge: conn.id === props.activeConnectionId ? "active" : undefined,
              icon: "table",
              payload: { connectionId: conn.id, database: db, tableName: tbl },
            });
          }
          if (out.length >= 100) return out;
        }
      }
    }
    return out;
  }

  if (props.mode === "query") {
    return props.queries
      .filter((q) => !needle || q.title.toLowerCase().includes(needle))
      .slice(0, 100)
      .map((q) => {
        const connName = props.connections.find((c) => c.id === q.connectionId)?.name ?? "General";
        return {
          key: q.id,
          title: q.title,
          subtitle: `${connName}${q.database ? ` · ${q.database}` : ""}`,
          icon: "query" as AppIconName,
          payload: q,
        };
      });
  }

  if (props.mode === "notebook") {
    const out: SearchResultItem[] = [];
    for (const nb of notebookLibrary.value.notebooks) {
      const pages = notebookLibrary.value.pages.filter((p) => p.notebookId === nb.id);
      if (!needle || nb.name.toLowerCase().includes(needle)) {
        for (const p of pages) {
          out.push({
            key: p.id,
            title: `${nb.name} / ${p.title}`,
            subtitle: nb.diaryMode ? "Diary Notebook" : "Notebook",
            icon: nb.diaryMode ? "diary" : "notebook",
            payload: { pageId: p.id, title: p.title, diaryMode: !!nb.diaryMode },
          });
        }
      } else {
        for (const p of pages) {
          if (p.title.toLowerCase().includes(needle)) {
            out.push({
              key: p.id,
              title: `${nb.name} / ${p.title}`,
              subtitle: nb.diaryMode ? "Diary Notebook" : "Notebook",
              icon: nb.diaryMode ? "diary" : "notebook",
              payload: { pageId: p.id, title: p.title, diaryMode: !!nb.diaryMode },
            });
          }
        }
      }
      if (out.length >= 100) break;
    }
    return out;
  }

  if (props.mode === "file") {
    return sqlFileList.value
      .filter((f) => !needle || f.name.toLowerCase().includes(needle) || f.path.toLowerCase().includes(needle))
      .slice(0, 100)
      .map((f) => ({
        key: f.path,
        title: f.name,
        subtitle: f.path.replace("::", " / "),
        icon: "file" as AppIconName,
        payload: f.path,
      }));
  }

  return contentMatches.value.map((m, idx) => ({
    key: `${m.source}:${m.idOrPath}:${m.line}:${idx}`,
    title: `${m.title}:${m.line}`,
    subtitle: m.snippet,
    badge: m.source === "file" ? "File" : "Query",
    icon: m.source === "file" ? "file" : "query",
    payload: m,
  }));
});

async function selectItem(item: SearchResultItem) {
  if (props.mode === "table") {
    emit("open-table", item.payload as { connectionId: string; database?: string; tableName: string });
    emit("close");
    return;
  }
  if (props.mode === "query") {
    emit("open-query", item.payload as SavedQuery);
    emit("close");
    return;
  }
  if (props.mode === "notebook") {
    emit("open-page", item.payload as { pageId: string; title: string; diaryMode: boolean });
    emit("close");
    return;
  }
  if (props.mode === "file") {
    const res = await api.readSqlFile(String(item.payload));
    emit("open-file", res);
    emit("close");
    return;
  }
  const match = item.payload as ContentSearchMatch;
  if (match.source === "file") {
    const res = await api.readSqlFile(match.idOrPath);
    emit("open-file", res);
  } else {
    const q = props.queries.find((x) => x.id === match.idOrPath);
    if (q) emit("open-query", q);
  }
  emit("close");
}

function handleKeyDown(ev: KeyboardEvent) {
  if (ev.key === "Escape") {
    ev.preventDefault();
    emit("close");
  } else if (ev.key === "ArrowDown") {
    ev.preventDefault();
    if (items.value.length > 0) {
      selectedIndex.value = (selectedIndex.value + 1) % items.value.length;
      scrollSelectedIntoView();
    }
  } else if (ev.key === "ArrowUp") {
    ev.preventDefault();
    if (items.value.length > 0) {
      selectedIndex.value = (selectedIndex.value - 1 + items.value.length) % items.value.length;
      scrollSelectedIntoView();
    }
  } else if (ev.key === "PageDown") {
    ev.preventDefault();
    if (items.value.length > 0) {
      selectedIndex.value = Math.min(items.value.length - 1, selectedIndex.value + 8);
      scrollSelectedIntoView();
    }
  } else if (ev.key === "PageUp") {
    ev.preventDefault();
    if (items.value.length > 0) {
      selectedIndex.value = Math.max(0, selectedIndex.value - 8);
      scrollSelectedIntoView();
    }
  } else if (ev.key === "Enter") {
    if (ev.target === inputRef.value || !(ev.target instanceof HTMLButtonElement)) {
      ev.preventDefault();
      const target = items.value[selectedIndex.value];
      if (target) void selectItem(target);
    }
  }
}

const MODE_TABS: Array<{ id: QuickSearchMode; label: string; shortcut: string }> = [
  { id: "table", label: "Tables", shortcut: "Ctrl+T" },
  { id: "query", label: "Queries", shortcut: "Ctrl+Q" },
  { id: "notebook", label: "Notebooks", shortcut: "Ctrl+N" },
  { id: "file", label: "Files", shortcut: "Ctrl+F" },
  { id: "content", label: "Content", shortcut: "Ctrl+Shift+F" },
];
</script>

<template>
  <AppModal :open="open" align-top z-index-class="z-[95]" aria-label="Quick search" @close="emit('close')">
    <div
      tabindex="-1"
      class="w-full max-w-2xl dbn-panel border dbn-border rounded-xl shadow-2xl overflow-hidden flex flex-col focus:outline-none"
      @keydown="handleKeyDown"
    >
      <!-- Mode Tabs -->
      <div class="flex items-center justify-between px-3 py-2 border-b dbn-border dbn-elevated">
        <div class="flex items-center gap-1" role="tablist" aria-label="Search modes">
          <button
            v-for="tab in MODE_TABS"
            :key="tab.id"
            type="button"
            role="tab"
            :aria-selected="mode === tab.id"
            class="px-2.5 py-1 rounded text-[11px] font-medium flex items-center gap-1.5"
            :class="mode === tab.id ? 'dbn-accent-active' : 'dbn-muted hover:opacity-100'"
            @click="emit('update:mode', tab.id)"
          >
            <span>{{ tab.label }}</span>
            <span class="text-[11px] opacity-70 font-mono">{{ tab.shortcut }}</span>
          </button>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('close')">
          <X class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- Search Input -->
      <div class="relative border-b dbn-border">
        <Search class="w-4 h-4 dbn-muted absolute left-3 top-3" />
        <input
          ref="inputRef"
          v-model="queryText"
          data-autofocus
          aria-label="Search query"
          class="w-full bg-transparent pl-9 pr-3 py-2.5 text-sm focus:ring-1 focus:ring-inset focus:ring-[var(--dbn-accent)]"
          :placeholder="
            mode === 'content'
              ? 'Search inside SQL files and saved queries...'
              : `Search ${mode}s by name...`
          "
        />
      </div>

      <!-- Results -->
      <div ref="resultsContainerRef" class="max-h-[55vh] overflow-y-auto p-1.5 space-y-0.5 text-xs">
        <div v-if="mode === 'content' && loadingContent" class="p-4 text-center dbn-muted">
          Searching content...
        </div>
        <div v-else-if="items.length === 0" class="p-4 text-center dbn-muted">
          {{ mode === "content" && !queryText.trim() ? "Type text to search across files and queries." : "No matching items." }}
        </div>
        <button
          v-for="(item, idx) in items"
          :key="item.key"
          :ref="(el) => setItemRef(idx, el)"
          type="button"
          class="w-full px-3 py-2 rounded-md flex items-center justify-between gap-2 text-left"
          :class="idx === selectedIndex ? 'dbn-accent-active' : 'hover:opacity-85'"
          @mouseenter="selectedIndex = idx"
          @click="selectItem(item)"
        >
          <div class="flex items-center gap-2.5 min-w-0">
            <AppIcon :name="item.icon" size-class="w-4 h-4 flex-shrink-0" />
            <div class="min-w-0">
              <div class="font-medium truncate">{{ item.title }}</div>
              <div class="text-[11px] dbn-muted truncate">{{ item.subtitle }}</div>
            </div>
          </div>
          <span v-if="item.badge" class="text-[11px] px-1.5 py-0.5 rounded border dbn-border dbn-elevated flex-shrink-0">
            {{ item.badge }}
          </span>
        </button>
      </div>
    </div>
  </AppModal>
</template>
