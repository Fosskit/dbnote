<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { Database, FolderArchive, Loader2, Settings2, ShieldCheck, Table2 } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import { api, type BackupDatabaseTarget, type ConnectionConfig } from "@/lib/api";

export interface BackupDumpConfig {
  connectionId: string;
  databases: BackupDatabaseTarget[];
  outputPath: string;
  outputMode: "single_file" | "per_database";
  compression: "none" | "zip" | "gzip";
  addTimestamp: boolean;
  includeCreateDatabase: boolean;
  includeSchema: boolean;
  includeData: boolean;
  dropBeforeCreate: boolean;
  ifNotExists: boolean;
  includeIndexes: boolean;
  includeTriggers: boolean;
  includeViews: boolean;
  includeRoutines: boolean;
  includeEvents: boolean;
  disableForeignKeys: boolean;
  singleTransaction: boolean;
  lockTables: boolean;
  insertMode: "extended" | "single" | "insert_ignore" | "replace";
  insertBatchSize: number;
  completeInserts: boolean;
  hexBlob: boolean;
}

const props = defineProps<{
  mode: "backup" | "dump";
  connections: ConnectionConfig[];
  modelValue: BackupDumpConfig;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", val: BackupDumpConfig): void;
}>();

const cfg = computed({
  get: () => props.modelValue,
  set: (v) => emit("update:modelValue", v),
});

const connectionOptions = computed<SelectOption<string>[]>(() =>
  props.connections
    .filter((c) => c.driver !== "redis")
    .map((c) => ({ value: c.id, label: c.name, hint: `${c.driver} (${c.environment})` })),
);

const outputModeOptions: SelectOption<"single_file" | "per_database">[] = [
  { value: "single_file", label: "Single Combined File" },
  { value: "per_database", label: "One File per Database" },
];

const compressionOptions: SelectOption<"none" | "zip" | "gzip">[] = [
  { value: "zip", label: "ZIP Archive (.zip)" },
  { value: "gzip", label: "GZIP (.sql.gz)" },
  { value: "none", label: "Plain SQL (.sql)" },
];

const insertModeOptions: SelectOption<"extended" | "single" | "insert_ignore" | "replace">[] = [
  { value: "extended", label: "Extended Multi-Row INSERT (Fastest)" },
  { value: "single", label: "Single-Row INSERTs (Portable)" },
  { value: "insert_ignore", label: "INSERT IGNORE" },
  { value: "replace", label: "REPLACE INTO" },
];

const databases = ref<string[]>([]);
const loadingDbs = ref(false);
const dbFilter = ref("");
const activeDb = ref<string>("");
const tableFilter = ref("");
const tablesByDb = reactive<Record<string, string[]>>({});
const loadingTables = reactive<Record<string, boolean>>({});

const filteredDbs = computed(() => {
  const q = dbFilter.value.trim().toLowerCase();
  return q ? databases.value.filter((d) => d.toLowerCase().includes(q)) : databases.value;
});

const activeDbTarget = computed(() =>
  cfg.value.databases.find((d) => (d.database || "") === activeDb.value) ?? null,
);

const filteredTables = computed(() => {
  const all = tablesByDb[activeDb.value] ?? [];
  const q = tableFilter.value.trim().toLowerCase();
  return q ? all.filter((t) => t.toLowerCase().includes(q)) : all;
});

const selectionSummary = computed(() => {
  const dbCount = cfg.value.databases.length;
  const allCount = cfg.value.databases.filter((d) => d.allTables).length;
  const explicitTables = cfg.value.databases.reduce((acc, d) => acc + (d.allTables ? 0 : d.tables.length), 0);
  if (dbCount === 0) return "No databases selected";
  if (allCount === dbCount) return `${dbCount} DB(s) · All tables`;
  return `${dbCount} DB(s) · ${allCount} full + ${explicitTables} selected table(s)`;
});

async function loadDatabases() {
  databases.value = [];
  activeDb.value = "";
  if (!cfg.value.connectionId) return;
  loadingDbs.value = true;
  try {
    const list = await api.listDatabases(cfg.value.connectionId);
    databases.value = list;
    const conn = props.connections.find((c) => c.id === cfg.value.connectionId);
    const defaultDb = conn?.database && list.includes(conn.database) ? conn.database : (list[0] ?? "");
    const firstSelected = cfg.value.databases.find((d) => d.database && list.includes(d.database))?.database;
    const targetDb = firstSelected || defaultDb;
    if (targetDb) {
      activeDb.value = targetDb;
      if (cfg.value.databases.length === 0) {
        cfg.value.databases = [{ database: targetDb, allTables: true, tables: [] }];
      }
      void loadTablesForDb(targetDb);
    }
  } finally {
    loadingDbs.value = false;
  }
}

async function loadTablesForDb(db: string) {
  if (!cfg.value.connectionId || !db || tablesByDb[db]) return;
  loadingTables[db] = true;
  try {
    tablesByDb[db] = await api.listTables(cfg.value.connectionId, db);
  } catch {
    tablesByDb[db] = [];
  } finally {
    loadingTables[db] = false;
  }
}

function isDbSelected(db: string): boolean {
  return cfg.value.databases.some((d) => d.database === db);
}

function toggleDb(db: string, checked: boolean) {
  if (checked) {
    if (!isDbSelected(db)) {
      cfg.value.databases = [...cfg.value.databases, { database: db, allTables: true, tables: [] }];
    }
    activeDb.value = db;
    void loadTablesForDb(db);
  } else {
    cfg.value.databases = cfg.value.databases.filter((d) => d.database !== db);
  }
}

function selectAllDbs() {
  const existing = new Map(cfg.value.databases.map((d) => [d.database || "", d]));
  cfg.value.databases = filteredDbs.value.map((db) => existing.get(db) ?? { database: db, allTables: true, tables: [] });
}

function clearAllDbs() {
  cfg.value.databases = [];
}

function focusDb(db: string) {
  activeDb.value = db;
  void loadTablesForDb(db);
}

function toggleTableForActiveDb(tbl: string, checked: boolean) {
  const target = activeDbTarget.value;
  if (!target) return;
  if (checked) {
    if (!target.tables.includes(tbl)) target.tables = [...target.tables, tbl];
  } else {
    target.tables = target.tables.filter((t) => t !== tbl);
  }
}

function selectAllTablesForActiveDb() {
  const target = activeDbTarget.value;
  if (!target) return;
  target.allTables = false;
  target.tables = Array.from(new Set([...target.tables, ...filteredTables.value]));
}

function clearTablesForActiveDb() {
  const target = activeDbTarget.value;
  if (!target) return;
  target.allTables = false;
  target.tables = [];
}

watch(
  () => cfg.value.connectionId,
  () => {
    for (const k of Object.keys(tablesByDb)) delete tablesByDb[k];
    void loadDatabases();
  },
  { immediate: true },
);

watch(
  () => cfg.value.databases.map((d) => d.database).join("\0"),
  () => {
    const first = cfg.value.databases[0]?.database;
    if (first && databases.value.includes(first) && activeDb.value !== first) {
      activeDb.value = first;
      void loadTablesForDb(first);
    }
  },
);
</script>

<template>
  <div class="grid grid-cols-12 gap-4">
    <!-- LEFT: Server, Multi-Database & Per-Database Table Selection -->
    <div class="col-span-5 space-y-3">
      <div>
        <label class="block text-[11px] dbn-muted mb-1">Server Connection</label>
        <AppSelect v-model="cfg.connectionId" :options="connectionOptions" placeholder="Select server..." />
      </div>

      <!-- Databases Checklist -->
      <div class="rounded-lg border dbn-border dbn-elevated p-2.5 space-y-2">
        <div class="flex items-center justify-between gap-2">
          <span class="font-semibold flex items-center gap-1.5">
            <Database class="w-3.5 h-3.5 dbn-text-violet" />
            Databases
          </span>
          <div class="flex items-center gap-1">
            <button type="button" class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px]" @click="selectAllDbs">All</button>
            <button type="button" class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px]" @click="clearAllDbs">None</button>
          </div>
        </div>
        <input
          v-model="dbFilter"
          type="text"
          placeholder="Filter databases..."
          class="w-full px-2 py-1 rounded border dbn-border dbn-input text-[11px]"
        />
        <div v-if="loadingDbs" class="py-3 text-center dbn-muted flex items-center justify-center gap-1.5">
          <Loader2 class="w-3.5 h-3.5 animate-spin" /> Loading databases...
        </div>
        <div v-else class="max-h-40 overflow-y-auto space-y-1 pr-1">
          <div
            v-for="db in filteredDbs"
            :key="db"
            class="flex items-center justify-between gap-2 px-1.5 py-1 rounded cursor-pointer border transition-colors"
            :class="activeDb === db ? 'dbn-accent-active' : 'border-transparent dbn-hover-subtle'"
            @click="focusDb(db)"
          >
            <div class="min-w-0 flex items-center gap-1.5" @click.stop>
              <AppCheckbox :model-value="isDbSelected(db)" :label="db" @update:model-value="toggleDb(db, $event)" />
            </div>
            <span
              v-if="isDbSelected(db)"
              class="text-[11px] px-1.5 py-0.5 rounded dbn-track dbn-muted flex-shrink-0"
            >
              {{
                cfg.databases.find((d) => d.database === db)?.allTables
                  ? "All tables"
                  : `${cfg.databases.find((d) => d.database === db)?.tables.length ?? 0} tables`
              }}
            </span>
          </div>
        </div>
      </div>

      <!-- Per-Database Table Selection -->
      <div class="rounded-lg border dbn-border dbn-elevated p-2.5 space-y-2">
        <div class="flex items-center justify-between gap-2">
          <span class="font-semibold flex items-center gap-1.5 truncate">
            <Table2 class="w-3.5 h-3.5 dbn-text-success flex-shrink-0" />
            <span class="truncate">{{ activeDb ? `Tables: ${activeDb}` : "Select a database" }}</span>
          </span>
          <span class="text-[11px] dbn-muted flex-shrink-0">{{ selectionSummary }}</span>
        </div>

        <template v-if="activeDbTarget">
          <div class="flex items-center justify-between gap-2">
            <AppCheckbox v-model="activeDbTarget.allTables" label="Include all tables in this database" />
            <div v-if="!activeDbTarget.allTables" class="flex items-center gap-1">
              <button type="button" class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px]" @click="selectAllTablesForActiveDb">All</button>
              <button type="button" class="min-h-6 px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px]" @click="clearTablesForActiveDb">None</button>
            </div>
          </div>

          <template v-if="!activeDbTarget.allTables">
            <input
              v-model="tableFilter"
              type="text"
              placeholder="Filter tables..."
              class="w-full px-2 py-1 rounded border dbn-border dbn-input text-[11px]"
            />
            <div v-if="loadingTables[activeDb]" class="py-2 text-center dbn-muted">Loading tables...</div>
            <div v-else class="max-h-40 overflow-y-auto grid grid-cols-2 gap-1 pr-1">
              <AppCheckbox
                v-for="tbl in filteredTables"
                :key="tbl"
                :model-value="activeDbTarget.tables.includes(tbl)"
                :label="tbl"
                @update:model-value="toggleTableForActiveDb(tbl, $event)"
              />
            </div>
          </template>
        </template>
        <div v-else class="py-3 text-[11px] dbn-muted text-center">
          Check a database above to configure its tables.
        </div>
      </div>
    </div>

    <!-- RIGHT: Categorized Backup / Dump Options -->
    <div class="col-span-7 space-y-3">
      <!-- Output & Compression -->
      <div class="rounded-lg border dbn-border dbn-elevated p-3 space-y-2.5">
        <div class="font-semibold flex items-center gap-1.5">
          <FolderArchive class="w-3.5 h-3.5 dbn-text-info" />
          Output &amp; Compression
        </div>
        <div>
          <label class="block text-[11px] dbn-muted mb-1">Output File / Folder Path</label>
          <input v-model="cfg.outputPath" type="text" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="block text-[11px] dbn-muted mb-1">Multi-DB Output Mode</label>
            <AppSelect v-model="cfg.outputMode" :options="outputModeOptions" />
          </div>
          <div>
            <label class="block text-[11px] dbn-muted mb-1">Compression</label>
            <AppSelect v-model="cfg.compression" :options="compressionOptions" />
          </div>
        </div>
        <AppCheckbox v-model="cfg.addTimestamp" label="Append timestamp (_YYYYMMDD_HHMMSS) to output filename" />
      </div>

      <!-- Objects & Structure -->
      <div class="rounded-lg border dbn-border dbn-elevated p-3 space-y-2">
        <div class="font-semibold flex items-center gap-1.5">
          <Settings2 class="w-3.5 h-3.5 dbn-text-warning" />
          Objects &amp; Structure
        </div>
        <div class="grid grid-cols-3 gap-2">
          <AppCheckbox v-model="cfg.includeSchema" label="Schema (CREATE TABLE)" />
          <AppCheckbox v-model="cfg.includeData" label="Data (INSERT)" />
          <AppCheckbox v-model="cfg.includeCreateDatabase" label="CREATE DATABASE / USE" />
          <AppCheckbox v-model="cfg.includeViews" label="Views" />
          <AppCheckbox v-model="cfg.includeTriggers" label="Triggers" />
          <AppCheckbox v-model="cfg.includeRoutines" label="Routines (Proc / Func)" />
          <AppCheckbox v-model="cfg.includeEvents" label="Scheduled Events" />
        </div>
      </div>

      <!-- SQL & Transaction Options -->
      <div class="rounded-lg border dbn-border dbn-elevated p-3 space-y-2.5">
        <div class="font-semibold flex items-center gap-1.5">
          <ShieldCheck class="w-3.5 h-3.5 dbn-text-success" />
          SQL, Consistency &amp; INSERT Format
        </div>
        <div class="grid grid-cols-3 gap-2">
          <AppCheckbox v-model="cfg.dropBeforeCreate" label="DROP TABLE IF EXISTS" />
          <AppCheckbox v-model="cfg.ifNotExists" label="CREATE IF NOT EXISTS" />
          <AppCheckbox v-model="cfg.disableForeignKeys" label="Disable FK Checks" />
          <AppCheckbox v-model="cfg.singleTransaction" label="Single Transaction" />
          <AppCheckbox v-model="cfg.lockTables" label="LOCK TABLES WRITE" />
          <AppCheckbox v-model="cfg.completeInserts" label="Include Column Names" />
          <AppCheckbox v-model="cfg.hexBlob" label="Hex BLOBs (0x...)" />
        </div>
        <div class="grid grid-cols-3 gap-3 pt-1">
          <div class="col-span-2">
            <label class="block text-[11px] dbn-muted mb-1">INSERT Mode</label>
            <AppSelect v-model="cfg.insertMode" :options="insertModeOptions" />
          </div>
          <div>
            <label class="block text-[11px] dbn-muted mb-1">Rows per INSERT</label>
            <input v-model.number="cfg.insertBatchSize" type="number" min="1" max="5000" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
