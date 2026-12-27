<script setup lang="ts">
import { ChevronDown, ChevronRight } from "lucide-vue-next";
import type { SqlFileNode } from "@/lib/api";
import AppIcon from "@/components/ui/AppIcon.vue";

defineOptions({ name: "SqlFileTreeNode" });

defineProps<{
  node: SqlFileNode;
  expandedDirs: Record<string, boolean>;
}>();

const emit = defineEmits<{
  (e: "toggle-dir", path: string): void;
  (e: "open-file", path: string): void;
  (e: "delete-node", path: string): void;
  (e: "detach-root", rootId: string): void;
  (e: "context-menu", payload: { event: MouseEvent; node: SqlFileNode }): void;
}>();
</script>

<template>
  <div v-if="node.isDir">
    <div
      data-nav-item
      tabindex="-1"
      class="group flex items-center justify-between px-1.5 py-1 rounded hover:opacity-85 cursor-pointer"
      @click="emit('toggle-dir', node.path)"
      @contextmenu.prevent.stop="emit('context-menu', { event: $event, node })"
    >
      <span class="flex items-center gap-1.5 truncate">
        <ChevronDown
          v-if="expandedDirs[node.path] ?? node.isRoot"
          class="w-3 h-3 dbn-muted flex-shrink-0"
        />
        <ChevronRight v-else class="w-3 h-3 dbn-muted flex-shrink-0" />
        <AppIcon
          :name="node.isRoot ? 'sql-files' : 'folder'"
          size-class="w-3.5 h-3.5 dbn-text-warning flex-shrink-0"
        />
        <span class="truncate" :class="node.isRoot ? 'font-medium' : ''">{{ node.name }}</span>
      </span>

      <button
        v-if="node.isRoot && node.rootId && node.rootId !== 'default'"
        type="button"
        title="Detach Folder"
        class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-warning)] w-6 h-6 flex items-center justify-center rounded"
        @click.stop="emit('detach-root', node.rootId)"
      >
        <AppIcon name="unlink" size-class="w-3 h-3" />
      </button>
      <button
        v-else-if="!node.isRoot"
        type="button"
        title="Delete Folder"
        class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
        @click.stop="emit('delete-node', node.path)"
      >
        <AppIcon name="trash" size-class="w-3 h-3" />
      </button>
    </div>

    <div v-if="expandedDirs[node.path] ?? node.isRoot" class="pl-3.5 space-y-0.5">
      <SqlFileTreeNode
        v-for="child in node.children"
        :key="child.path"
        :node="child"
        :expanded-dirs="expandedDirs"
        @toggle-dir="emit('toggle-dir', $event)"
        @open-file="emit('open-file', $event)"
        @delete-node="emit('delete-node', $event)"
        @detach-root="emit('detach-root', $event)"
        @context-menu="emit('context-menu', $event)"
      />
    </div>
  </div>

  <div
    v-else
    data-nav-item
    tabindex="-1"
    class="group flex items-center justify-between px-1.5 py-1 pl-5 rounded hover:opacity-85 cursor-pointer"
    @click="emit('open-file', node.path)"
    @contextmenu.prevent.stop="emit('context-menu', { event: $event, node })"
  >
    <span class="flex items-center gap-1.5 truncate">
      <AppIcon name="file" size-class="w-3.5 h-3.5 text-blue-400 flex-shrink-0" />
      <span class="truncate">{{ node.name }}</span>
    </span>
    <button
      type="button"
      title="Delete File"
      class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-danger)] w-6 h-6 flex items-center justify-center rounded"
      @click.stop="emit('delete-node', node.path)"
    >
      <AppIcon name="trash" size-class="w-3 h-3" />
    </button>
  </div>
</template>
