<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileSpreadsheet,
  KeyRound,
  Plus,
  Table2,
  Upload,
  X,
} from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppModal from "@/components/ui/AppModal.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import {
  api,
  type ConnectionConfig,
  type DriverKind,
  type ExcelColumnMapping,
  type ExcelImportResult,
  type ExcelNewColumnSpec,
  type ExcelPreviewResponse,
  type TableColumnInfo,
} from "@/lib/api";

const props = defineProps<{
  open: boolean;
  connections: ConnectionConfig[];
  initialConnectionId?: string;
  initialDatabase?: string;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "imported", payload: { connectionId: string; database?: string; tableName: string }): void;
  (e: "open-table", payload: { connectionId: string; database?: string; tableName: string }): void;
}>();

const fileInputRef = ref<HTMLInputElement | null>(null);
const filename = ref("");
const contentBase64 = ref("");
const selectedSheet = ref("");
const hasHeader = ref(true);
const preview = ref<ExcelPreviewResponse | null>(null);
const loadingPreview = ref(false);

const targetConnectionId = ref("");
const targetDatabase = ref("");
const databases = ref<string[]>([]);
const existingTables = ref<string[]>([]);
const existingColumns = ref<TableColumnInfo[]>([]);
const mode = ref<"create" | "existing">("create");
const newTableName = ref("");
const existingTableName = ref("");
const autoIdPk = ref(true);

const newColumns = ref<ExcelNewColumnSpec[]>([]);
const mappings = ref<ExcelColumnMapping[]>([]);
const activeSubTab = ref<"columns" | "preview" | "ddl">("columns");

const importing = ref(false);
const prodConfirmed = ref(false);
const errorMsg = ref<string | null>(null);
const importResult = ref<ExcelImportResult | null>(null);

const isTargetProd = computed(() => selectedConnection.value?.environment === "prod");

const sqlConnections = computed(() => props.connections.filter((c) => c.driver !== "redis"));

const selectedConnection = computed(
  () => sqlConnections.value.find((c) => c.id === targetConnectionId.value) ?? null,
);

const currentDriver = computed<DriverKind>(() => selectedConnection.value?.driver ?? "mariadb");

const connectionOptions = computed<SelectOption<string>[]>(() =>
  sqlConnections.value.map((c) => ({ value: c.id, label: c.name, hint: c.driver })),
);

const databaseOptions = computed<SelectOption<string>[]>(() =>
  databases.value.map((d) => ({ value: d, label: d })),
);

const sheetOptions = computed<SelectOption<string>[]>(() =>
  (preview.value?.sheets ?? []).map((s) => ({ value: s, label: s })),
);

const existingTableOptions = computed<SelectOption<string>[]>(() =>
  existingTables.value.map((t) => ({ value: t, label: t })),
);

const existingColOptions = computed<SelectOption<string>[]>(() => [
  { value: "", label: "(Skip column)" },
  ...existingColumns.value.map((c) => ({
    value: c.name,
    label: c.name,
    hint: `${c.dataType}${c.primaryKey ? " PK" : ""}`,
  })),
]);

const dataTypeOptions = computed<SelectOption<string>[]>(() => {
  if (currentDriver.value === "sqlite") {
    return ["INTEGER", "REAL", "TEXT", "NUMERIC", "BLOB"].map((t) => ({ value: t, label: t }));
  }
  if (currentDriver.value === "clickhouse") {
    return ["Int64", "Int32", "Float64", "Bool", "Date", "DateTime", "String"].map((t) => ({
      value: t,
      label: t,
    }));
  }
  return [
    "INT",
    "BIGINT",
    "DOUBLE",
    "DECIMAL(18,4)",
    "BOOLEAN",
    "DATE",
    "DATETIME",
    "VARCHAR(64)",
    "VARCHAR(100)",
    "VARCHAR(255)",
    "VARCHAR(500)",
    "TEXT",
  ].map((t) => ({ value: t, label: t }));
});

function sanitizeTableName(raw: string): string {
  const base = raw
    .replace(/\.[^.]+$/, "")
    .replace(/[^A-Za-z0-9_]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .toLowerCase();
  return base || "imported_table";
}

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen) return;
    errorMsg.value = null;
    importResult.value = null;
    prodConfirmed.value = false;
    const nextConnId = props.initialConnectionId || sqlConnections.value[0]?.id || "";
    const sameConn = targetConnectionId.value === nextConnId;
    targetConnectionId.value = nextConnId;
    targetDatabase.value = props.initialDatabase || "";
    if (sameConn && nextConnId && targetDatabase.value) {
      try {
        existingTables.value = await api.listTables(nextConnId, targetDatabase.value);
      } catch {
        existingTables.value = [];
      }
    }
  },
);

watch(currentDriver, () => {
  if (contentBase64.value) {
    void loadPreview();
  }
});

watch(mode, (m) => {
  if (m !== "create" && activeSubTab.value === "ddl") {
    activeSubTab.value = "columns";
  }
});

watch(targetConnectionId, async (cid) => {
  prodConfirmed.value = false;
  databases.value = [];
  existingTables.value = [];
  existingColumns.value = [];
  if (!cid) return;
  try {
    const dbs = await api.listDatabases(cid);
    databases.value = dbs;
    if (!targetDatabase.value || !dbs.includes(targetDatabase.value)) {
      const connDb = selectedConnection.value?.database;
      targetDatabase.value = connDb && dbs.includes(connDb) ? connDb : dbs[0] || "";
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
});

watch(targetDatabase, async (db) => {
  existingTables.value = [];
  existingTableName.value = "";
  existingColumns.value = [];
  if (!targetConnectionId.value || !db) return;
  try {
    const tbls = await api.listTables(targetConnectionId.value, db);
    existingTables.value = tbls;
    if (tbls.length > 0) {
      existingTableName.value = tbls[0];
    }
  } catch {
    existingTables.value = [];
  }
});

watch(existingTableName, async (tbl) => {
  existingColumns.value = [];
  if (!targetConnectionId.value || !tbl) return;
  try {
    existingColumns.value = await api.listColumns(
      targetConnectionId.value,
      tbl,
      targetDatabase.value || undefined,
    );
    autoMatchMappings();
  } catch {
    existingColumns.value = [];
  }
});

function autoMatchMappings() {
  if (!preview.value) return;
  const targetLookup = new Map(existingColumns.value.map((c) => [c.name.toLowerCase(), c.name]));
  mappings.value = preview.value.columns.map((col) => {
    const exact =
      targetLookup.get(col.targetName.toLowerCase()) ??
      targetLookup.get(col.sourceName.toLowerCase()) ??
      "";
    return {
      sourceIndex: col.sourceIndex,
      sourceName: col.sourceName,
      targetColumn: exact,
    };
  });
}

async function loadPreview(sheet?: string) {
  if (!contentBase64.value) return;
  loadingPreview.value = true;
  errorMsg.value = null;
  importResult.value = null;
  try {
    const res = await api.previewExcelImport({
      filename: filename.value,
      contentBase64: contentBase64.value,
      sheetName: sheet || selectedSheet.value || undefined,
      hasHeader: hasHeader.value,
      driver: currentDriver.value,
    });
    preview.value = res;
    selectedSheet.value = res.activeSheet;
    if (!newTableName.value) {
      newTableName.value = sanitizeTableName(filename.value);
    }
    newColumns.value = res.columns.map((c) => ({
      sourceIndex: c.sourceIndex,
      sourceName: c.sourceName,
      targetName: c.targetName,
      dataType: c.inferredType,
      nullable: c.nullable,
      primaryKey: false,
      indexed: false,
      include: true,
    }));
    autoMatchMappings();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    loadingPreview.value = false;
  }
}

function handleFileSelect(file: File | undefined) {
  if (!file) return;
  filename.value = file.name;
  newTableName.value = sanitizeTableName(file.name);
  selectedSheet.value = "";
  const reader = new FileReader();
  reader.onload = () => {
    contentBase64.value = String(reader.result || "");
    void loadPreview();
  };
  reader.readAsDataURL(file);
}

function onInputChange(ev: Event) {
  const input = ev.target as HTMLInputElement;
  handleFileSelect(input.files?.[0]);
  input.value = "";
}

function onDrop(ev: DragEvent) {
  const file = ev.dataTransfer?.files?.[0];
  handleFileSelect(file);
}

function onTogglePk(col: ExcelNewColumnSpec, checked: boolean) {
  col.primaryKey = checked;
  if (checked) {
    col.nullable = false;
    autoIdPk.value = false;
  }
}

const generatedDdl = computed(() => {
  const tbl = newTableName.value.trim() || "imported_table";
  const included = newColumns.value.filter((c) => c.include && c.targetName.trim());
  const lines: string[] = [];
  if (autoIdPk.value) {
    lines.push(
      currentDriver.value === "sqlite"
        ? '  "id" INTEGER PRIMARY KEY AUTOINCREMENT'
        : "  `id` BIGINT NOT NULL AUTO_INCREMENT",
    );
  }
  const pkCols = included.filter((c) => c.primaryKey).map((c) => c.targetName.trim());
  for (const c of included) {
    const q = currentDriver.value === "sqlite" ? `"${c.targetName}"` : `\`${c.targetName}\``;
    const nullSql = c.nullable && !c.primaryKey ? " NULL" : " NOT NULL";
    lines.push(`  ${q} ${c.dataType}${nullSql}`);
  }
  if (autoIdPk.value && currentDriver.value !== "sqlite") {
    lines.push("  PRIMARY KEY (`id`)");
  } else if (pkCols.length > 0 && !(autoIdPk.value && currentDriver.value === "sqlite")) {
    const pks = pkCols
      .map((p) => (currentDriver.value === "sqlite" ? `"${p}"` : `\`${p}\``))
      .join(", ");
    lines.push(`  PRIMARY KEY (${pks})`);
  }
  for (const c of included) {
    if (c.indexed && !c.primaryKey && currentDriver.value !== "sqlite") {
      lines.push(`  INDEX \`idx_${tbl}_${c.targetName}\` (\`${c.targetName}\`)`);
    }
  }
  const tableRef =
    targetDatabase.value && currentDriver.value !== "sqlite"
      ? `\`${targetDatabase.value}\`.\`${tbl}\``
      : `\`${tbl}\``;
  return `CREATE TABLE ${tableRef} (\n${lines.join(",\n")}\n);`;
});

const canImport = computed(() => {
  if (!preview.value || !targetConnectionId.value || importing.value) return false;
  if (isTargetProd.value && !prodConfirmed.value) return false;
  if (mode.value === "create") {
    return (
      newTableName.value.trim().length > 0 &&
      newColumns.value.some((c) => c.include && c.targetName.trim().length > 0)
    );
  }
  return (
    existingTableName.value.trim().length > 0 &&
    mappings.value.some((m) => m.targetColumn.trim().length > 0)
  );
});

async function runImport() {
  if (!canImport.value || !preview.value) return;
  importing.value = true;
  errorMsg.value = null;
  importResult.value = null;
  const tbl = mode.value === "create" ? newTableName.value.trim() : existingTableName.value.trim();
  try {
    const res = await api.executeExcelImport({
      connectionId: targetConnectionId.value,
      database: targetDatabase.value || undefined,
      mode: mode.value,
      tableName: tbl,
      filename: filename.value,
      contentBase64: contentBase64.value,
      sheetName: selectedSheet.value,
      hasHeader: hasHeader.value,
      autoIdPk: mode.value === "create" ? autoIdPk.value : false,
      allowDestructive: isTargetProd.value ? prodConfirmed.value : false,
      newColumns: mode.value === "create" ? newColumns.value : [],
      mappings: mode.value === "existing" ? mappings.value : [],
    });
    importResult.value = res;
    emit("imported", {
      connectionId: targetConnectionId.value,
      database: targetDatabase.value || undefined,
      tableName: res.tableName,
    });
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    importing.value = false;
  }
}
</script>

<template>
  <AppModal :open="open" aria-label="Import Excel data" @close="emit('close')">
    <div class="w-[94vw] max-w-5xl h-[86vh] dbn-panel border dbn-border rounded-xl shadow-2xl flex flex-col overflow-hidden text-xs">
      <!-- Header -->
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border dbn-elevated flex-shrink-0">
        <div class="flex items-center gap-2.5">
          <FileSpreadsheet class="w-4 h-4 dbn-text-success" />
          <div>
            <h2 class="text-sm font-semibold">Import Excel Data</h2>
            <p class="text-[11px] dbn-muted">
              Select a workbook &amp; sheet, then map into an existing table or create a new table with types, primary key, and indexes.
            </p>
          </div>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <!-- Body -->
      <div class="flex-1 overflow-hidden flex flex-col p-4 gap-3">
        <!-- File & Sheet Row -->
        <input
          ref="fileInputRef"
          type="file"
          accept=".xlsx,.xlsm"
          class="hidden"
          @change="onInputChange"
        />

        <div
          v-if="!preview"
          class="flex-1 border-2 border-dashed dbn-border rounded-xl flex flex-col items-center justify-center gap-3 p-8 dbn-elevated/40 cursor-pointer hover:opacity-90"
          @click="fileInputRef?.click()"
          @dragover.prevent
          @drop.prevent="onDrop"
        >
          <Upload class="w-8 h-8 dbn-text-success" />
          <div class="text-center space-y-1">
            <div class="text-sm font-medium">
              {{ loadingPreview ? "Reading Excel workbook..." : "Drop an Excel file (.xlsx / .xlsm) here or click to browse" }}
            </div>
            <div class="text-[11px] dbn-muted">
              Sheets, headers, sample values, and SQL column types are detected automatically.
            </div>
          </div>
        </div>

        <template v-else>
          <!-- Configuration Grid -->
          <div class="grid grid-cols-12 gap-2.5 p-3 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
            <div class="col-span-4 flex items-center justify-between gap-2 rounded border dbn-border dbn-panel px-2.5 py-1.5">
              <div class="flex items-center gap-2 min-w-0">
                <FileSpreadsheet class="w-4 h-4 dbn-text-success flex-shrink-0" />
                <div class="min-w-0">
                  <div class="font-medium truncate">{{ filename }}</div>
                  <div class="text-[11px] dbn-muted">{{ preview.totalRows.toLocaleString() }} rows · {{ preview.columns.length }} columns</div>
                </div>
              </div>
              <button
                type="button"
                class="px-2 py-1 rounded border dbn-border dbn-elevated text-[11px] flex-shrink-0"
                @click="fileInputRef?.click()"
              >
                Change
              </button>
            </div>

            <div class="col-span-3 space-y-1">
              <label class="text-[11px] dbn-muted uppercase tracking-wider">Sheet</label>
              <AppSelect
                v-model="selectedSheet"
                :options="sheetOptions"
                @change="loadPreview(String($event))"
              />
            </div>

            <div class="col-span-2 flex items-end pb-1.5">
              <AppCheckbox
                v-model="hasHeader"
                label="First row is header"
                @update:model-value="loadPreview()"
              />
            </div>

            <div class="col-span-3 space-y-1">
              <label class="text-[11px] dbn-muted uppercase tracking-wider">Connection</label>
              <AppSelect v-model="targetConnectionId" :options="connectionOptions" placeholder="Select connection..." />
            </div>

            <div class="col-span-3 space-y-1">
              <label class="text-[11px] dbn-muted uppercase tracking-wider">Database</label>
              <AppSelect v-model="targetDatabase" :options="databaseOptions" placeholder="Select database..." />
            </div>

            <div class="col-span-4 space-y-1">
              <label class="text-[11px] dbn-muted uppercase tracking-wider">Import Mode</label>
              <div class="grid grid-cols-2 gap-1 rounded border dbn-border dbn-panel p-0.5">
                <button
                  type="button"
                  class="px-2 py-1 rounded text-[11px] font-medium flex items-center justify-center gap-1"
                  :class="mode === 'create' ? 'dbn-accent-active' : 'dbn-muted'"
                  @click="mode = 'create'"
                >
                  <Plus class="w-3 h-3" /> Create New Table
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded text-[11px] font-medium flex items-center justify-center gap-1"
                  :class="mode === 'existing' ? 'dbn-accent-active' : 'dbn-muted'"
                  @click="mode = 'existing'"
                >
                  <Table2 class="w-3 h-3" /> Existing Table
                </button>
              </div>
            </div>

            <div class="col-span-5 space-y-1">
              <label class="text-[11px] dbn-muted uppercase tracking-wider">
                {{ mode === "create" ? "New Table Name" : "Target Table" }}
              </label>
              <input
                v-if="mode === 'create'"
                v-model="newTableName"
                class="w-full rounded border dbn-input px-2.5 py-1.5 text-xs"
                placeholder="table_name"
              />
              <AppSelect
                v-else
                v-model="existingTableName"
                :options="existingTableOptions"
                placeholder="Select target table..."
              />
            </div>
          </div>

          <!-- Sub-tabs & Options -->
          <div class="flex items-center justify-between flex-shrink-0">
            <div class="flex items-center gap-1">
              <button
                type="button"
                class="px-3 py-1.5 rounded-md text-xs font-medium border"
                :class="activeSubTab === 'columns' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
                @click="activeSubTab = 'columns'"
              >
                {{ mode === "create" ? "Columns & Types" : "Column Mapping" }}
              </button>
              <button
                type="button"
                class="px-3 py-1.5 rounded-md text-xs font-medium border"
                :class="activeSubTab === 'preview' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
                @click="activeSubTab = 'preview'"
              >
                Data Preview ({{ Math.min(20, preview.totalRows) }} rows)
              </button>
              <button
                v-if="mode === 'create'"
                type="button"
                class="px-3 py-1.5 rounded-md text-xs font-medium border"
                :class="activeSubTab === 'ddl' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
                @click="activeSubTab = 'ddl'"
              >
                CREATE TABLE SQL
              </button>
            </div>

            <div v-if="mode === 'create' && activeSubTab === 'columns'" class="flex items-center gap-4">
              <AppCheckbox v-model="autoIdPk" label="Auto-increment 'id' Primary Key" />
            </div>
          </div>

          <!-- Tab Content -->
          <div class="flex-1 overflow-auto rounded-lg border dbn-border">
            <!-- Create New Table Columns -->
            <table v-if="activeSubTab === 'columns' && mode === 'create'" class="w-full text-left border-collapse">
              <thead class="sticky top-0 dbn-elevated border-b dbn-border text-[11px] dbn-muted z-10">
                <tr>
                  <th class="px-2.5 py-2 w-10">Use</th>
                  <th class="px-2.5 py-2">Excel Column &amp; Samples</th>
                  <th class="px-2.5 py-2 w-48">Target Column</th>
                  <th class="px-2.5 py-2 w-44">Data Type</th>
                  <th class="px-2.5 py-2 w-16 text-center">Null</th>
                  <th class="px-2.5 py-2 w-16 text-center">PK</th>
                  <th class="px-2.5 py-2 w-16 text-center">Index</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="col in newColumns"
                  :key="col.sourceIndex"
                  class="border-b dbn-border last:border-b-0"
                  :class="col.include ? '' : 'opacity-45'"
                >
                  <td class="px-2.5 py-2">
                    <AppCheckbox v-model="col.include" />
                  </td>
                  <td class="px-2.5 py-2">
                    <div class="font-medium">{{ col.sourceName }}</div>
                    <div class="text-[11px] dbn-muted truncate max-w-[260px]">
                      {{ preview.columns[col.sourceIndex]?.sampleValues.join(" · ") || "No non-empty samples" }}
                    </div>
                  </td>
                  <td class="px-2.5 py-2">
                    <input
                      v-model="col.targetName"
                      :disabled="!col.include"
                      class="w-full rounded border dbn-input px-2 py-1 text-xs font-mono"
                    />
                  </td>
                  <td class="px-2.5 py-2">
                    <AppSelect
                      v-model="col.dataType"
                      :options="dataTypeOptions"
                      :disabled="!col.include"
                    />
                  </td>
                  <td class="px-2.5 py-2 text-center">
                    <div class="inline-flex">
                      <AppCheckbox v-model="col.nullable" :disabled="!col.include || col.primaryKey" />
                    </div>
                  </td>
                  <td class="px-2.5 py-2 text-center">
                    <div class="inline-flex items-center gap-1">
                      <AppCheckbox
                        :model-value="col.primaryKey"
                        :disabled="!col.include"
                        @update:model-value="onTogglePk(col, $event)"
                      />
                      <KeyRound v-if="col.primaryKey" class="w-3 h-3 dbn-text-warning" />
                    </div>
                  </td>
                  <td class="px-2.5 py-2 text-center">
                    <div class="inline-flex">
                      <AppCheckbox v-model="col.indexed" :disabled="!col.include || col.primaryKey" />
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>

            <!-- Existing Table Column Mapping -->
            <table v-else-if="activeSubTab === 'columns' && mode === 'existing'" class="w-full text-left border-collapse">
              <thead class="sticky top-0 dbn-elevated border-b dbn-border text-[11px] dbn-muted z-10">
                <tr>
                  <th class="px-3 py-2">Excel Column &amp; Samples</th>
                  <th class="px-2 py-2 w-8"></th>
                  <th class="px-3 py-2 w-72">Target Table Column</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="m in mappings" :key="m.sourceIndex" class="border-b dbn-border last:border-b-0">
                  <td class="px-3 py-2">
                    <div class="font-medium">{{ m.sourceName }}</div>
                    <div class="text-[11px] dbn-muted truncate max-w-[360px]">
                      {{ preview.columns[m.sourceIndex]?.sampleValues.join(" · ") || "No non-empty samples" }}
                    </div>
                  </td>
                  <td class="px-2 py-2 dbn-muted">
                    <ArrowRight class="w-3.5 h-3.5" />
                  </td>
                  <td class="px-3 py-2">
                    <AppSelect v-model="m.targetColumn" :options="existingColOptions" />
                  </td>
                </tr>
              </tbody>
            </table>

            <!-- Data Preview -->
            <table v-else-if="activeSubTab === 'preview'" class="w-full text-left border-collapse font-mono text-[11px]">
              <thead class="sticky top-0 dbn-elevated border-b dbn-border">
                <tr>
                  <th class="px-2.5 py-1.5 dbn-muted">#</th>
                  <th v-for="col in preview.columns" :key="col.sourceIndex" class="px-2.5 py-1.5 whitespace-nowrap">
                    {{ col.sourceName }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, rIdx) in preview.previewRows" :key="rIdx" class="border-b dbn-border last:border-b-0">
                  <td class="px-2.5 py-1 dbn-muted">{{ rIdx + 1 }}</td>
                  <td v-for="(cell, cIdx) in row" :key="cIdx" class="px-2.5 py-1 max-w-[220px] truncate">
                    {{ cell === null || cell === undefined ? "" : String(cell) }}
                  </td>
                </tr>
              </tbody>
            </table>

            <!-- Generated DDL -->
            <pre v-else class="p-3 font-mono text-xs whitespace-pre-wrap">{{ generatedDdl }}</pre>
          </div>
        </template>

        <div
          v-if="isTargetProd"
          class="flex items-center justify-between gap-2 rounded-md border dbn-alert-error px-3 py-2 flex-shrink-0"
        >
          <span>
            <strong>PRODUCTION TARGET:</strong> Importing into <strong>{{ selectedConnection?.name }}</strong>.
          </span>
          <AppCheckbox v-model="prodConfirmed" label="Confirm PRODUCTION import" />
        </div>

        <!-- Error / Success Banners -->
        <div
          v-if="errorMsg"
          class="flex items-center gap-2 rounded-md border dbn-alert-error px-3 py-2 flex-shrink-0"
        >
          <AlertCircle class="w-4 h-4 flex-shrink-0" />
          <span class="truncate">{{ errorMsg }}</span>
        </div>

        <div
          v-if="importResult"
          class="flex items-center justify-between gap-2 rounded-md border dbn-alert-success px-3 py-2 flex-shrink-0"
        >
          <div class="flex items-center gap-2">
            <CheckCircle2 class="w-4 h-4 flex-shrink-0" />
            <span>
              {{ importResult.createdTable ? "Created" : "Updated" }}
              <strong>{{ importResult.tableName }}</strong> and imported
              <strong>{{ importResult.insertedRows.toLocaleString() }}</strong> rows.
            </span>
          </div>
          <button
            type="button"
            class="px-2.5 py-1 rounded dbn-accent-btn text-xs"
            @click="
              emit('open-table', {
                connectionId: targetConnectionId,
                database: targetDatabase || undefined,
                tableName: importResult.tableName,
              });
              emit('close');
            "
          >
            Open Table
          </button>
        </div>
      </div>

      <!-- Footer -->
      <div class="flex items-center justify-between px-4 py-3 border-t dbn-border dbn-elevated flex-shrink-0">
        <div class="text-[11px] dbn-muted">
          <template v-if="preview">
            Sheet: <strong>{{ selectedSheet }}</strong> · {{ preview.totalRows.toLocaleString() }} rows ready
          </template>
          <template v-else>
            Supports .xlsx and .xlsm workbooks
          </template>
        </div>
        <div class="flex items-center gap-2">
          <button type="button" class="px-3 py-1.5 rounded border dbn-border dbn-panel" @click="emit('close')">
            Close
          </button>
          <button
            type="button"
            :disabled="!canImport"
            class="px-4 py-1.5 rounded dbn-accent-btn font-medium disabled:opacity-45"
            @click="runImport"
          >
            {{ importing ? "Importing..." : "Import Data" }}
          </button>
        </div>
      </div>
    </div>
  </AppModal>
</template>
