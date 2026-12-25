<script setup lang="ts">
import { FileSpreadsheet } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import type { PanelId } from "@/composables/useWorkspaceLayout";

defineProps<{
  panelId: PanelId;
}>();

const emit = defineEmits<{
  (e: "open-drivers"): void;
  (e: "import-excel"): void;
  (e: "new-group"): void;
  (e: "new-connection"): void;
  (e: "new-query"): void;
  (e: "new-notebook"): void;
  (e: "attach-folder"): void;
  (e: "new-sql-folder"): void;
  (e: "new-sql-file"): void;
  (e: "refresh-sql-files"): void;
  (e: "refresh-active-connections"): void;
  (e: "refresh-snapshots"): void;
}>();
</script>

<template>
  <template v-if="panelId === 'explorer'">
    <button type="button" aria-label="Import Excel" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="Import Excel" @click.stop="emit('import-excel')">
      <FileSpreadsheet class="w-3.5 h-3.5 dbn-text-success" />
    </button>
    <button type="button" aria-label="Driver Manager" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="Driver Manager" @click.stop="emit('open-drivers')">
      <AppIcon name="drivers" size-class="w-3.5 h-3.5" />
    </button>
    <button type="button" aria-label="New Connection Group" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="New Connection Group" @click.stop="emit('new-group')">
      <AppIcon name="folder-plus" size-class="w-3.5 h-3.5" />
    </button>
    <button type="button" aria-label="New Connection" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="New Connection" @click.stop="emit('new-connection')">
      <AppIcon name="plus" size-class="w-3.5 h-3.5" />
    </button>
  </template>
  <button
    v-else-if="panelId === 'queries'"
    type="button"
    aria-label="New Query"
    class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors"
    title="New Query"
    @click.stop="emit('new-query')"
  >
    <AppIcon name="plus" size-class="w-3.5 h-3.5" />
  </button>
  <button
    v-else-if="panelId === 'notebooks'"
    type="button"
    aria-label="New Notebook"
    class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors"
    title="New Notebook"
    @click.stop="emit('new-notebook')"
  >
    <AppIcon name="folder-plus" size-class="w-3.5 h-3.5" />
  </button>
  <template v-else-if="panelId === 'sql-files'">
    <button type="button" aria-label="Attach Folder" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="Attach Folder" @click.stop="emit('attach-folder')">
      <AppIcon name="link" size-class="w-3.5 h-3.5" />
    </button>
    <button type="button" aria-label="New Folder" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="New Folder" @click.stop="emit('new-sql-folder')">
      <AppIcon name="folder-plus" size-class="w-3.5 h-3.5" />
    </button>
    <button type="button" aria-label="New SQL File" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="New SQL File" @click.stop="emit('new-sql-file')">
      <AppIcon name="plus" size-class="w-3.5 h-3.5" />
    </button>
    <button type="button" aria-label="Refresh" class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors" title="Refresh" @click.stop="emit('refresh-sql-files')">
      <AppIcon name="refresh" size-class="w-3.5 h-3.5" />
    </button>
  </template>
  <button
    v-else-if="panelId === 'active-connections'"
    type="button"
    aria-label="Refresh Active Sessions"
    class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors"
    title="Refresh Active Sessions"
    @click.stop="emit('refresh-active-connections')"
  >
    <AppIcon name="refresh" size-class="w-3.5 h-3.5" />
  </button>
  <button
    v-else-if="panelId === 'snapshots'"
    type="button"
    aria-label="Refresh Snapshots"
    class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors"
    title="Refresh Snapshots"
    @click.stop="emit('refresh-snapshots')"
  >
    <AppIcon name="refresh" size-class="w-3.5 h-3.5" />
  </button>
</template>
