<script setup lang="ts">
import { ChevronDown, ChevronRight, FileSpreadsheet } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import ExplorerTableNode from "@/features/explorer/ExplorerTableNode.vue";
import type { ConnectionConfig, TableDetails } from "@/lib/api";

defineProps<{
  conn: ConnectionConfig;
  connected: boolean;
  active: boolean;
  expanded: boolean;
  loading: boolean;
  error?: string;
  dbFilterOpen: boolean;
  allDatabases: string[];
  visibleDatabases: string[];
  expandedDbs: Record<string, boolean>;
  loadingDb: Record<string, boolean>;
  tablesByDb: Record<string, string[]>;
  expandedTables: Record<string, boolean>;
  loadingTableDetails: Record<string, boolean>;
  tableDetailsError: Record<string, string>;
  tableDetailsByKey: Record<string, TableDetails>;
  isTableActive: (connId: string, db: string, tbl: string) => boolean;
  isDbChecked: (conn: ConnectionConfig, db: string) => boolean;
}>();

const emit = defineEmits<{
  (e: "toggle-conn"): void;
  (e: "context-menu-conn", ev: MouseEvent): void;
  (e: "toggle-db-filter"): void;
  (e: "refresh-conn"): void;
  (e: "edit-conn"): void;
  (e: "delete-conn"): void;
  (e: "toggle-db-visibility", db: string): void;
  (e: "toggle-db", db: string): void;
  (e: "context-menu-db", payload: { ev: MouseEvent; db: string }): void;
  (e: "import-excel", db: string): void;
  (e: "open-table", payload: { db: string; tableName: string }): void;
  (e: "toggle-table", payload: { db: string; tableName: string }): void;
  (e: "open-table-details", payload: { db: string; tableName: string; subTab: "columns" | "indexes" | "fks" | "triggers" | "ddl" }): void;
  (e: "context-menu-table", payload: { ev: MouseEvent; db: string; tableName: string }): void;
  (e: "context-menu-column", payload: { ev: MouseEvent; db: string; tableName: string; column: string; dataType?: string; nullable?: boolean }): void;
  (e: "context-menu-index", payload: { ev: MouseEvent; db: string; tableName: string; indexName: string }): void;
  (e: "context-menu-fk", payload: { ev: MouseEvent; db: string; tableName: string; fkName: string }): void;
  (e: "context-menu-trigger", payload: { ev: MouseEvent; db: string; tableName: string; triggerName: string }): void;
}>();

function envBadgeClass(env: ConnectionConfig["environment"]): string {
  if (env === "prod") return "bg-rose-500/15 dbn-text-danger border-rose-500/40";
  if (env === "staging") return "bg-amber-500/15 dbn-text-warning border-amber-500/40";
  return "dbn-elevated dbn-muted dbn-border";
}
</script>

<template>
  <div>
    <div
      data-nav-item
      tabindex="-1"
      class="group flex items-center justify-between h-7 px-1.5 rounded border border-transparent cursor-pointer"
      :class="active ? 'dbn-accent-active font-medium' : 'hover:opacity-85'"
      @click="emit('toggle-conn')"
      @contextmenu.prevent.stop="emit('context-menu-conn', $event)"
    >
      <span class="flex items-center gap-1.5 min-w-0">
        <ChevronDown v-if="expanded" class="w-3 h-3 flex-shrink-0 dbn-muted" />
        <ChevronRight v-else class="w-3 h-3 flex-shrink-0 dbn-muted" />
        <AppIcon name="server" size-class="w-3.5 h-3.5 flex-shrink-0 dbn-text-info" />
        <span
          class="w-1.5 h-1.5 rounded-full flex-shrink-0"
          :class="connected ? '' : 'border dbn-border opacity-50'"
          :style="connected ? { backgroundColor: 'var(--dbn-success)' } : undefined"
          :title="connected ? 'Connected' : 'Disconnected'"
        />
        <span class="truncate">{{ conn.name }}</span>
        <span class="px-1 rounded border text-[11px]" :class="envBadgeClass(conn.environment)">
          {{ conn.environment }}
        </span>
      </span>
      <span class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 flex items-center gap-0.5 flex-shrink-0">
        <button
          v-if="conn.driver !== 'redis'"
          type="button"
          aria-label="Filter visible databases"
          class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100"
          title="Filter visible databases"
          @click.stop="emit('toggle-db-filter')"
        >
          <AppIcon name="filter" size-class="w-3 h-3" />
        </button>
        <button
          type="button"
          aria-label="Refresh databases"
          class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100"
          title="Refresh"
          @click.stop="emit('refresh-conn')"
        >
          <AppIcon name="refresh" size-class="w-3 h-3" />
        </button>
        <button
          type="button"
          aria-label="Edit connection"
          class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:opacity-100"
          title="Edit"
          @click.stop="emit('edit-conn')"
        >
          <AppIcon name="edit" size-class="w-3 h-3" />
        </button>
        <button
          type="button"
          aria-label="Delete connection"
          class="w-6 h-6 flex items-center justify-center rounded dbn-hover dbn-muted hover:text-[var(--dbn-danger)]"
          title="Delete"
          @click.stop="emit('delete-conn')"
        >
          <AppIcon name="trash" size-class="w-3 h-3" />
        </button>
      </span>
    </div>

    <!-- Database Visibility Checklist -->
    <div
      v-if="dbFilterOpen && allDatabases.length > 0"
      class="ml-4 my-1 p-2 rounded border dbn-border dbn-elevated space-y-1 max-h-40 overflow-y-auto"
    >
      <div class="text-[11px] font-medium dbn-muted">Visible Databases</div>
      <div v-for="db in allDatabases" :key="db" class="flex items-center gap-1.5 text-[11px]">
        <AppCheckbox :model-value="isDbChecked(conn, db)" @change="emit('toggle-db-visibility', db)">
          <span class="truncate">{{ db }}</span>
        </AppCheckbox>
      </div>
    </div>

    <!-- Databases under connection -->
    <div v-if="expanded" class="pl-3.5 space-y-px mt-0.5">
      <div v-if="loading" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
      <div v-else-if="error" class="text-[11px] dbn-text-danger px-2 py-0.5 break-words">
        {{ error }}
      </div>
      <div v-for="db in visibleDatabases" :key="db">
        <div
          data-nav-item
          tabindex="-1"
          class="group flex items-center justify-between h-6 px-1.5 rounded hover:opacity-85 cursor-pointer"
          @click="emit('toggle-db', db)"
          @contextmenu.prevent.stop="emit('context-menu-db', { ev: $event, db })"
        >
          <span class="flex items-center gap-1.5 truncate">
            <ChevronDown v-if="expandedDbs[`${conn.id}:${db}`]" class="w-3 h-3 dbn-muted" />
            <ChevronRight v-else class="w-3 h-3 dbn-muted" />
            <AppIcon name="database" size-class="w-3 h-3 dbn-text-violet flex-shrink-0" />
            <span class="truncate">{{ db }}</span>
          </span>
          <button
            v-if="conn.driver !== 'redis'"
            type="button"
            title="Import Excel into this database"
            class="opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 dbn-muted hover:text-[var(--dbn-success)] w-6 h-6 flex items-center justify-center rounded"
            @click.stop="emit('import-excel', db)"
          >
            <FileSpreadsheet class="w-3 h-3" />
          </button>
        </div>

        <!-- Tables under database -->
        <div v-if="expandedDbs[`${conn.id}:${db}`]" class="pl-3.5 space-y-px">
          <div v-if="loadingDb[`${conn.id}:${db}`]" class="text-[11px] dbn-muted px-2 py-0.5">Loading...</div>
          <ExplorerTableNode
            v-for="tbl in tablesByDb[`${conn.id}:${db}`] ?? []"
            :key="tbl"
            :connection-id="conn.id"
            :database="db"
            :table-name="tbl"
            :active="isTableActive(conn.id, db, tbl)"
            :expanded="!!expandedTables[`${conn.id}:${db}:${tbl}`]"
            :loading="!!loadingTableDetails[`${conn.id}:${db}:${tbl}`]"
            :error="tableDetailsError[`${conn.id}:${db}:${tbl}`]"
            :details="tableDetailsByKey[`${conn.id}:${db}:${tbl}`]"
            @open-table="emit('open-table', { db, tableName: tbl })"
            @toggle-expand="emit('toggle-table', { db, tableName: tbl })"
            @open-details="emit('open-table-details', { db, tableName: tbl, subTab: $event })"
            @context-menu-table="emit('context-menu-table', { ev: $event, db, tableName: tbl })"
            @context-menu-column="emit('context-menu-column', { ev: $event.ev, db, tableName: tbl, column: $event.column, dataType: $event.dataType, nullable: $event.nullable })"
            @context-menu-index="emit('context-menu-index', { ev: $event.ev, db, tableName: tbl, indexName: $event.indexName })"
            @context-menu-fk="emit('context-menu-fk', { ev: $event.ev, db, tableName: tbl, fkName: $event.fkName })"
            @context-menu-trigger="emit('context-menu-trigger', { ev: $event.ev, db, tableName: tbl, triggerName: $event.triggerName })"
          />
        </div>
      </div>
    </div>
  </div>
</template>
