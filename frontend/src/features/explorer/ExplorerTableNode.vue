<script setup lang="ts">
import { reactive } from "vue";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import type { TableDetails } from "@/lib/api";

defineProps<{
  connectionId: string;
  database: string;
  tableName: string;
  active?: boolean;
  expanded: boolean;
  loading?: boolean;
  error?: string;
  details?: TableDetails;
}>();

const emit = defineEmits<{
  (e: "open-table"): void;
  (e: "toggle-expand"): void;
  (e: "open-details", subTab: "columns" | "indexes" | "fks" | "triggers" | "ddl"): void;
  (e: "context-menu-table", ev: MouseEvent): void;
  (e: "context-menu-column", payload: { ev: MouseEvent; column: string }): void;
}>();

const openSections = reactive<Record<string, boolean>>({
  columns: false,
  indexes: false,
  fks: false,
  triggers: false,
});

function toggleSection(sec: "columns" | "indexes" | "fks" | "triggers") {
  openSections[sec] = !openSections[sec];
}
</script>

<template>
  <div>
  <!-- Table Row: clicking row opens Table Data; clicking chevron expands tree -->
  <div
    data-nav-item
    tabindex="-1"
    :data-nav-active="active ? 'true' : undefined"
    class="group flex items-center justify-between px-1.5 py-0.5 rounded border border-transparent cursor-pointer transition-colors"
    :class="active ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
    @click="emit('open-table')"
    @contextmenu.prevent="emit('context-menu-table', $event)"
  >
    <span class="flex items-center gap-1 truncate">
      <button
        type="button"
        aria-label="Expand table structure"
        class="w-6 h-6 -ml-1 flex items-center justify-center rounded dbn-hover dbn-muted"
        title="Expand table structure"
        @click.stop="emit('toggle-expand')"
      >
        <ChevronDown v-if="expanded" class="w-3 h-3" />
        <ChevronRight v-else class="w-3 h-3" />
      </button>
      <AppIcon name="table" size-class="w-3 h-3 text-emerald-400 flex-shrink-0" />
      <span class="truncate">{{ tableName }}</span>
    </span>
    <button
      type="button"
      title="Open Table Data"
      class="opacity-0 group-hover:opacity-100 dbn-muted hover:opacity-100 p-0.5 rounded"
      @click.stop="emit('open-table')"
    >
      <ExternalLink class="w-3 h-3" />
    </button>
  </div>

  <!-- Expanded Tree: Columns, Indexes, Foreign Keys, Triggers -->
  <div v-if="expanded" class="pl-5 space-y-0.5">
    <div v-if="loading && !details" class="text-[11px] dbn-muted px-1.5 py-0.5">Loading...</div>
    <div v-else-if="error && !details" class="text-[11px] text-rose-400 px-1.5 py-0.5 break-words">{{ error }}</div>
    <div v-else-if="details" class="space-y-0.5">
      <!-- Columns -->
      <div>
        <div
          class="flex items-center justify-between px-1 py-0.5 rounded hover:opacity-85 cursor-pointer text-[11px]"
          @click="toggleSection('columns')"
          @dblclick="emit('open-details', 'columns')"
        >
          <span class="flex items-center gap-1">
            <ChevronDown v-if="openSections.columns" class="w-2.5 h-2.5 dbn-muted" />
            <ChevronRight v-else class="w-2.5 h-2.5 dbn-muted" />
            <AppIcon name="columns" size-class="w-3 h-3 text-sky-400" />
            <span>Columns</span>
            <span class="text-[10px] dbn-muted">({{ details.columns.length }})</span>
          </span>
          <button
            type="button"
            class="text-[10px] dbn-muted hover:opacity-100 px-1"
            title="Manage Columns"
            @click.stop="emit('open-details', 'columns')"
          >
            Edit
          </button>
        </div>
        <div v-if="openSections.columns" class="pl-4 space-y-0.5">
          <div
            v-for="col in details.columns"
            :key="col.name"
            class="flex items-center justify-between px-1.5 py-0.5 text-[11px] dbn-muted cursor-pointer hover:opacity-100"
            @contextmenu.prevent="emit('context-menu-column', { ev: $event, column: col.name })"
          >
            <span class="flex items-center gap-1 truncate">
              <AppIcon v-if="col.primaryKey" name="key" size-class="w-2.5 h-2.5 text-amber-400 flex-shrink-0" />
              <AppIcon v-else name="columns" size-class="w-2.5 h-2.5 opacity-60 flex-shrink-0" />
              <span class="truncate">{{ col.name }}</span>
            </span>
            <span class="font-mono text-[10px] opacity-75 ml-2">{{ col.dataType }}</span>
          </div>
        </div>
      </div>

      <!-- Indexes -->
      <div>
        <div
          class="flex items-center justify-between px-1 py-0.5 rounded hover:opacity-85 cursor-pointer text-[11px]"
          @click="toggleSection('indexes')"
          @dblclick="emit('open-details', 'indexes')"
        >
          <span class="flex items-center gap-1">
            <ChevronDown v-if="openSections.indexes" class="w-2.5 h-2.5 dbn-muted" />
            <ChevronRight v-else class="w-2.5 h-2.5 dbn-muted" />
            <AppIcon name="key" size-class="w-3 h-3 text-amber-400" />
            <span>Indexes</span>
            <span class="text-[10px] dbn-muted">({{ details.indexes.length }})</span>
          </span>
          <button
            type="button"
            class="text-[10px] dbn-muted hover:opacity-100 px-1"
            title="Manage Indexes"
            @click.stop="emit('open-details', 'indexes')"
          >
            Edit
          </button>
        </div>
        <div v-if="openSections.indexes" class="pl-4 space-y-0.5">
          <div
            v-for="idx in details.indexes"
            :key="idx.name"
            class="flex items-center justify-between px-1.5 py-0.5 text-[11px] dbn-muted cursor-pointer hover:opacity-100"
            @click="emit('open-details', 'indexes')"
          >
            <span class="truncate">{{ idx.name }}</span>
            <span class="font-mono text-[10px] opacity-75 ml-2 truncate">{{ idx.columns.join(", ") }}</span>
          </div>
          <div v-if="details.indexes.length === 0" class="px-1.5 py-0.5 text-[10px] dbn-muted italic">None</div>
        </div>
      </div>

      <!-- Foreign Keys -->
      <div>
        <div
          class="flex items-center justify-between px-1 py-0.5 rounded hover:opacity-85 cursor-pointer text-[11px]"
          @click="toggleSection('fks')"
          @dblclick="emit('open-details', 'fks')"
        >
          <span class="flex items-center gap-1">
            <ChevronDown v-if="openSections.fks" class="w-2.5 h-2.5 dbn-muted" />
            <ChevronRight v-else class="w-2.5 h-2.5 dbn-muted" />
            <AppIcon name="link" size-class="w-3 h-3 text-violet-400" />
            <span>Foreign Keys</span>
            <span class="text-[10px] dbn-muted">({{ details.foreignKeys.length }})</span>
          </span>
          <button
            type="button"
            class="text-[10px] dbn-muted hover:opacity-100 px-1"
            title="Manage Foreign Keys"
            @click.stop="emit('open-details', 'fks')"
          >
            Edit
          </button>
        </div>
        <div v-if="openSections.fks" class="pl-4 space-y-0.5">
          <div
            v-for="fk in details.foreignKeys"
            :key="fk.name"
            class="flex items-center justify-between px-1.5 py-0.5 text-[11px] dbn-muted cursor-pointer hover:opacity-100"
            @click="emit('open-details', 'fks')"
          >
            <span class="truncate">{{ fk.column }} → {{ fk.referencedTable }}</span>
          </div>
          <div v-if="details.foreignKeys.length === 0" class="px-1.5 py-0.5 text-[10px] dbn-muted italic">None</div>
        </div>
      </div>

      <!-- Triggers -->
      <div>
        <div
          class="flex items-center justify-between px-1 py-0.5 rounded hover:opacity-85 cursor-pointer text-[11px]"
          @click="toggleSection('triggers')"
          @dblclick="emit('open-details', 'triggers')"
        >
          <span class="flex items-center gap-1">
            <ChevronDown v-if="openSections.triggers" class="w-2.5 h-2.5 dbn-muted" />
            <ChevronRight v-else class="w-2.5 h-2.5 dbn-muted" />
            <AppIcon name="play" size-class="w-3 h-3 text-rose-400" />
            <span>Triggers</span>
            <span class="text-[10px] dbn-muted">({{ details.triggers.length }})</span>
          </span>
          <button
            type="button"
            class="text-[10px] dbn-muted hover:opacity-100 px-1"
            title="View Triggers"
            @click.stop="emit('open-details', 'triggers')"
          >
            View
          </button>
        </div>
        <div v-if="openSections.triggers" class="pl-4 space-y-0.5">
          <div
            v-for="trg in details.triggers"
            :key="trg.name"
            class="flex items-center justify-between px-1.5 py-0.5 text-[11px] dbn-muted cursor-pointer hover:opacity-100"
            @click="emit('open-details', 'triggers')"
          >
            <span class="truncate">{{ trg.name }}</span>
            <span class="font-mono text-[10px] opacity-75 ml-2">{{ trg.timing }} {{ trg.event }}</span>
          </div>
          <div v-if="details.triggers.length === 0" class="px-1.5 py-0.5 text-[10px] dbn-muted italic">None</div>
        </div>
      </div>
    </div>
  </div>
</div>
</template>
