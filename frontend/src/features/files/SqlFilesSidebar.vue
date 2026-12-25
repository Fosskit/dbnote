<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type SqlFileNode } from "@/lib/api";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import SqlFileTreeNode from "@/features/files/SqlFileTreeNode.vue";
import { handleListKeydown } from "@/composables/useListKeyNav";
import { confirmAction } from "@/composables/useConfirm";

const emit = defineEmits<{
  (e: "open-file", payload: { path: string; content: string }): void;
}>();

const tree = ref<SqlFileNode[]>([]);
const search = ref("");
const listRef = ref<HTMLElement | null>(null);
const expandedDirs = reactive<Record<string, boolean>>({});
const newName = ref("");
const parentPath = ref("default::");
const createMode = ref<"file" | "folder" | null>(null);
const attachDialogOpen = ref(false);
const attachPathInput = ref("");
const errorMessage = ref("");
const ctxMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  node: SqlFileNode | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, node: null, items: [] });

function openPanelMenu(ev: MouseEvent) {
  ctxMenu.node = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "panel-new-file", label: "New SQL File", icon: "plus" },
    { id: "panel-new-folder", label: "New Folder", icon: "folder-plus" },
    { id: "panel-attach", label: "Attach Folder...", icon: "link" },
    { id: "div-panel", label: "", divider: true },
    { id: "panel-refresh", label: "Refresh Files", icon: "refresh" },
    { id: "panel-collapse-all", label: "Collapse All", icon: "folder" },
  ];
  ctxMenu.open = true;
}

function openNodeContextMenu(payload: { event: MouseEvent; node: SqlFileNode }) {
  const { event, node } = payload;
  ctxMenu.node = node;
  ctxMenu.x = event.clientX;
  ctxMenu.y = event.clientY;
  if (node.isDir) {
    const items: ContextMenuItem[] = [
      { id: "new-file", label: "New SQL File Here", icon: "plus" },
      { id: "new-folder", label: "New Folder Here", icon: "folder-plus" },
      { id: "copy-path", label: "Copy Path", icon: "copy" },
    ];
    if (node.isRoot) {
      items.push({ id: "attach", label: "Attach Folder...", icon: "link" });
      if (node.rootId && node.rootId !== "default") {
        items.push({ id: "div", label: "", divider: true });
        items.push({ id: "detach", label: "Detach Folder", icon: "unlink", danger: true });
      }
    } else {
      items.push({ id: "div", label: "", divider: true });
      items.push({ id: "delete", label: "Delete Folder", icon: "trash", danger: true });
    }
    ctxMenu.items = items;
  } else {
    ctxMenu.items = [
      { id: "open", label: "Open in Editor", icon: "file" },
      { id: "copy-path", label: "Copy Path", icon: "copy" },
      { id: "div", label: "", divider: true },
      { id: "delete", label: "Delete File", icon: "trash", danger: true },
    ];
  }
  ctxMenu.open = true;
}

async function onSelectContext(id: string) {
  if (id === "panel-new-file") {
    createMode.value = "file";
    return;
  }
  if (id === "panel-new-folder") {
    createMode.value = "folder";
    return;
  }
  if (id === "panel-attach") {
    await attachFolder();
    return;
  }
  if (id === "panel-refresh") {
    await loadTree();
    return;
  }
  if (id === "panel-collapse-all") {
    for (const k of Object.keys(expandedDirs)) expandedDirs[k] = false;
    return;
  }
  const node = ctxMenu.node;
  if (!node) return;
  if (id === "new-file") {
    parentPath.value = node.path;
    createMode.value = "file";
  } else if (id === "new-folder") {
    parentPath.value = node.path;
    createMode.value = "folder";
  } else if (id === "attach") {
    await attachFolder();
  } else if (id === "detach" && node.rootId) {
    await detachRoot(node.rootId);
  } else if (id === "open") {
    await openFile(node.path);
  } else if (id === "copy-path") {
    await navigator.clipboard?.writeText(node.path).catch(() => undefined);
  } else if (id === "delete") {
    await deleteNode(node.path);
  }
}

async function loadTree() {
  tree.value = await api.listSqlFiles();
  if (!folderOptions.value.some((o) => o.value === parentPath.value)) {
    parentPath.value = folderOptions.value[0]?.value ?? "default::";
  }
}

function collectFolderOptions(nodes: SqlFileNode[], prefix = ""): SelectOption<string>[] {
  const options: SelectOption<string>[] = [];
  for (const node of nodes) {
    if (!node.isDir) continue;
    const label = prefix ? `${prefix} / ${node.name}` : node.name;
    options.push({ value: node.path, label });
    options.push(...collectFolderOptions(node.children, label));
  }
  return options;
}

const folderOptions = computed<SelectOption<string>[]>(() => [
  { value: "default::", label: "/ (Root)" },
  ...collectFolderOptions(tree.value),
]);

function filterNodes(nodes: SqlFileNode[], query: string): SqlFileNode[] {
  if (!query) return nodes;
  const out: SqlFileNode[] = [];
  for (const node of nodes) {
    if (node.isDir) {
      const children = filterNodes(node.children, query);
      if (children.length > 0 || node.name.toLowerCase().includes(query)) {
        out.push({ ...node, children });
      }
    } else if (node.name.toLowerCase().includes(query)) {
      out.push(node);
    }
  }
  return out;
}

const visibleTree = computed(() => filterNodes(tree.value, search.value.trim().toLowerCase()));

function combineScopedPath(base: string, name: string): string {
  const cleanName = name.trim().replace(/^[/\\]+/, "");
  if (!base.includes("::")) return cleanName;
  const [rootId, rel] = base.split("::", 2);
  const cleanRel = rel ? `${rel.replace(/\/+$/, "")}/${cleanName}` : cleanName;
  return `${rootId}::${cleanRel}`;
}

async function handleCreate() {
  const raw = newName.value.trim();
  if (!raw || !createMode.value) return;
  errorMessage.value = "";
  try {
    const targetPath = combineScopedPath(parentPath.value, raw);
    if (createMode.value === "folder") {
      await api.createSqlFolder(targetPath);
    } else {
      const filePath = targetPath.endsWith(".sql") ? targetPath : `${targetPath}.sql`;
      await api.saveSqlFile(filePath, "-- New SQL script\nSELECT 1;\n");
    }
    expandedDirs[parentPath.value] = true;
    newName.value = "";
    createMode.value = null;
    await loadTree();
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : "Failed to create item.";
  }
}

async function attachFolder() {
  errorMessage.value = "";
  const pywebviewApi = (
    window as { pywebview?: { api?: { pick_folder?: () => Promise<string | string[] | null> } } }
  ).pywebview?.api;
  if (pywebviewApi?.pick_folder) {
    try {
      const picked = await pywebviewApi.pick_folder();
      const folderPath = Array.isArray(picked) ? picked[0] : picked;
      if (folderPath) {
        await api.attachSqlFolder(folderPath);
        await loadTree();
      }
      return;
    } catch (err) {
      errorMessage.value = err instanceof Error ? err.message : "Failed to attach folder.";
      return;
    }
  }
  attachDialogOpen.value = !attachDialogOpen.value;
}

async function submitAttachPath() {
  const path = attachPathInput.value.trim();
  if (!path) return;
  errorMessage.value = "";
  try {
    await api.attachSqlFolder(path);
    attachPathInput.value = "";
    attachDialogOpen.value = false;
    await loadTree();
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : "Failed to attach folder.";
  }
}

function findNodeByRootId(nodes: SqlFileNode[], rootId: string): SqlFileNode | null {
  for (const n of nodes) {
    if (n.rootId === rootId) return n;
    if (n.isDir) {
      const found = findNodeByRootId(n.children, rootId);
      if (found) return found;
    }
  }
  return null;
}

async function detachRoot(rootId: string) {
  const node = findNodeByRootId(tree.value, rootId);
  const ok = await confirmAction({
    title: "Detach Folder",
    message: `Detach folder "${node?.name ?? rootId}" from DBNotebook? Files on disk will not be deleted.`,
    confirmLabel: "Detach",
    danger: true,
  });
  if (!ok) return;
  await api.detachSqlRoot(rootId);
  await loadTree();
}

async function openFile(path: string) {
  const res = await api.readSqlFile(path);
  emit("open-file", res);
}

async function deleteNode(path: string) {
  const node = findNode(tree.value, path);
  const isDir = Boolean(node?.isDir);
  const name = node?.name ?? path;
  const ok = await confirmAction({
    title: isDir ? "Delete Folder" : "Delete SQL File",
    message: isDir
      ? `Delete folder "${name}" and all files inside it? This cannot be undone.`
      : `Delete file "${name}"? This cannot be undone.`,
    confirmLabel: "Delete",
    danger: true,
  });
  if (!ok) return;
  await api.deleteSqlPath(path);
  await loadTree();
}

function toggleDir(path: string) {
  const node = findNode(tree.value, path);
  const current = expandedDirs[path] ?? Boolean(node?.isRoot);
  expandedDirs[path] = !current;
}

function findNode(nodes: SqlFileNode[], path: string): SqlFileNode | null {
  for (const n of nodes) {
    if (n.path === path) return n;
    if (n.isDir) {
      const found = findNode(n.children, path);
      if (found) return found;
    }
  }
  return null;
}

onMounted(() => {
  void loadTree().catch(() => undefined);
});

function toggleCreate(mode: "file" | "folder") {
  createMode.value = createMode.value === mode ? null : mode;
  if (createMode.value) {
    attachDialogOpen.value = false;
  }
}

defineExpose({ refresh: loadTree, toggleCreate, attachFolder });
</script>

<template>
  <aside class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <div class="p-2 border-b dbn-border space-y-2 flex-shrink-0">
      <div v-if="attachDialogOpen" class="space-y-1.5 rounded border dbn-border dbn-elevated p-2">
        <div class="text-[11px] font-medium dbn-muted">Attach Local Folder</div>
        <div class="flex items-center gap-1">
          <input
            v-model="attachPathInput"
            class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
            placeholder="D:\path\to\sql-scripts"
            @keydown.enter.prevent="submitAttachPath"
          />
          <button type="button" class="px-2 py-1 rounded dbn-accent-btn text-xs" @click="submitAttachPath">
            Attach
          </button>
        </div>
      </div>

      <div v-if="createMode" class="space-y-1.5 rounded border dbn-border dbn-elevated p-2">
        <div class="text-[11px] font-medium dbn-muted">
          {{ createMode === "folder" ? "New Folder" : "New SQL File" }}
        </div>
        <AppSelect
          v-model="parentPath"
          :options="folderOptions"
          placeholder="Select parent folder..."
        />
        <div class="flex items-center gap-1">
          <input
            v-model="newName"
            class="flex-1 rounded border dbn-input px-2 py-1 text-xs"
            :placeholder="createMode === 'folder' ? 'folder-name' : 'query.sql'"
            @keydown.enter.prevent="handleCreate"
          />
          <button type="button" class="px-2 py-1 rounded dbn-accent-btn text-xs" @click="handleCreate">
            Add
          </button>
        </div>
      </div>

      <div v-if="errorMessage" class="text-[11px] dbn-text-danger">
        {{ errorMessage }}
      </div>

      <div class="relative">
        <AppIcon name="search" size-class="w-3.5 h-3.5 dbn-muted absolute left-2 top-1.5" />
        <input
          v-model="search"
          class="w-full rounded border dbn-input pl-7 pr-2 py-1 text-xs"
          placeholder="Search file names..."
        />
      </div>
    </div>

    <div
      ref="listRef"
      tabindex="0"
      class="flex-1 overflow-y-auto p-1.5 space-y-0.5 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[var(--dbn-accent)]"
      @keydown="handleListKeydown($event, listRef)"
      @contextmenu.prevent="openPanelMenu($event)"
    >
      <SqlFileTreeNode
        v-for="node in visibleTree"
        :key="node.path"
        :node="node"
        :expanded-dirs="expandedDirs"
        @toggle-dir="toggleDir"
        @open-file="openFile"
        @delete-node="deleteNode"
        @detach-root="detachRoot"
        @context-menu="openNodeContextMenu"
      />

      <div v-if="visibleTree.length === 0" class="dbn-muted p-3 text-center">
        No SQL files yet.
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
