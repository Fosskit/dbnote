<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  AlertCircle,
  ArrowRight,
  Database,
  KeyRound,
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
  type ExcelColumnSuggestion,
  type ExcelNewColumnSpec,
  type TableColumnInfo,
  type TransferStrategy,
} from "@/lib/api";

export interface TransferSourceSpec {
  kind: "table" | "rows";
  title: string;
  sourceConnectionId?: string;
  sourceDatabase?: string;
  sourceTable?: string;
  columns: string[];
  rows: unknown[][];
}

const props = defineProps<{
  open: boolean;
  connections: ConnectionConfig[];
  source: TransferSourceSpec | null;
  initialTargetConnectionId?: string;
  initialTargetDatabase?: string;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "transferred", payload: { connectionId: string; database?: string; tableName: string }): void;
}>();

const targetConnectionId = ref("");
const targetDatabase = ref("");
const databases = ref<string[]>([]);
const existingTables = ref<string[]>([]);
const existingColumns = ref<TableColumnInfo[]>([]);

const strategy = ref<TransferStrategy>("create");
const targetTableInput = ref("");
const existingTargetTable = ref("");
const autoIdPk = ref(false);
const cloneSourceDdl = ref(true);
const sourceTableDdl = ref<string | null>(null);
const batchSize = ref(500);
const advancedOpen = ref(false);
const disableForeignKeys = ref(false);
const disableUniqueChecks = ref(false);
const insertIgnore = ref(false);

const inferred = ref<ExcelColumnSuggestion[]>([]);
const newColumns = ref<ExcelNewColumnSpec[]>([]);
const mappings = ref<ExcelColumnMapping[]>([]);
const activeSubTab = ref<"columns" | "ddl">("columns");

const transferring = ref(false);
const prodConfirmed = ref(false);
const errorMsg = ref<string | null>(null);

const isTargetProd = computed(() => selectedConnection.value?.environment === "prod");

const sqlConnections = computed(() => props.connections.filter((c) => c.driver !== "redis"));
const selectedConnection = computed(
  () => sqlConnections.value.find((c) => c.id === targetConnectionId.value) ?? null,
);
const currentDriver = computed<DriverKind>(() => selectedConnection.value?.driver ?? "mariadb");
const sourceDriver = computed<DriverKind | null>(() => {
  const cid = props.source?.sourceConnectionId;
  if (!cid) return null;
  return props.connections.find((c) => c.id === cid)?.driver ?? null;
});
const isSameDriver = computed(() => props.source?.kind === "table" && sourceDriver.value === currentDriver.value);

const isCreateStrategy = computed(() => strategy.value === "create" || strategy.value === "drop_create");

const connectionOptions = computed<SelectOption<string>[]>(() =>
  sqlConnections.value.map((c) => ({ value: c.id, label: c.name, hint: c.driver })),
);
const databaseOptions = computed<SelectOption<string>[]>(() =>
  databases.value.map((d) => ({ value: d, label: d })),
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

const existingTableSet = computed(() => new Set(existingTables.value.map((t) => t.toLowerCase())));

const targetTableExists = computed(() => {
  const name = targetTableInput.value.trim().toLowerCase();
  return name.length > 0 && existingTableSet.value.has(name);
});

function suggestUniqueTableName(base: string): string {
  const clean = base.trim() || "table_copy";
  if (!existingTableSet.value.has(clean.toLowerCase())) return clean;
  const copy1 = `${clean}_copy`;
  if (!existingTableSet.value.has(copy1.toLowerCase())) return copy1;
  let idx = 2;
  while (existingTableSet.value.has(`${copy1}_${idx}`.toLowerCase()) && idx < 100) {
    idx += 1;
  }
  return `${copy1}_${idx}`;
}

const suggestedUniqueName = computed(() => suggestUniqueTableName(targetTableInput.value.trim() || props.source?.sourceTable || "table"));

const matchedColumnCount = computed(() => mappings.value.filter((m) => m.targetColumn.trim().length > 0).length);

const strategyOptions = computed<SelectOption<string>[]>(() => {
  const noExisting = existingTables.value.length === 0;
  return [
    {
      value: "create",
      label: "Create New Table",
      hint: targetTableExists.value ? "Disabled: table already exists" : "Creates a brand new table",
      disabled: targetTableExists.value,
    },
    {
      value: "drop_create",
      label: "Drop + Create (Safe Backup)",
      hint: targetTableExists.value ? "Backs up existing table first" : "Creates new table",
    },
    {
      value: "append",
      label: "Append (Insert)",
      hint: noExisting ? "No existing tables in target DB" : "Inserts into existing table",
      disabled: noExisting,
    },
    {
      value: "truncate_insert",
      label: "Truncate + Insert",
      hint: noExisting ? "No existing tables in target DB" : "Clears existing rows, then inserts",
      disabled: noExisting,
    },
    {
      value: "replace",
      label: "Replace (Upsert)",
      hint:
        currentDriver.value === "clickhouse"
          ? "Unsupported on ClickHouse"
          : noExisting
            ? "No existing tables in target DB"
            : "REPLACE INTO by key",
      disabled: currentDriver.value === "clickhouse" || noExisting,
    },
  ];
});

const dataTypeOptions = computed<SelectOption<string>[]>(() => {
  const base =
    currentDriver.value === "sqlite"
      ? ["INTEGER", "REAL", "TEXT", "NUMERIC", "BLOB"]
      : currentDriver.value === "clickhouse"
        ? ["Int64", "Int32", "Float64", "Bool", "Date", "DateTime", "String"]
        : [
            "INT",
            "BIGINT",
            "BIGINT UNSIGNED",
            "DOUBLE",
            "DECIMAL(18,4)",
            "BOOLEAN",
            "TINYINT(1)",
            "DATE",
            "DATETIME",
            "TIMESTAMP",
            "VARCHAR(64)",
            "VARCHAR(100)",
            "VARCHAR(255)",
            "VARCHAR(500)",
            "TEXT",
          ];
  const seen = new Set(base);
  for (const col of newColumns.value) {
    if (col.dataType && !seen.has(col.dataType)) {
      seen.add(col.dataType);
    }
  }
  return Array.from(seen).map((t) => ({ value: t, label: t }));
});

function autoMatchMappings() {
  const lookup = new Map(existingColumns.value.map((c) => [c.name.toLowerCase(), c.name]));
  mappings.value = inferred.value.map((c) => ({
    sourceIndex: c.sourceIndex,
    sourceName: c.sourceName,
    targetColumn: lookup.get(c.targetName.toLowerCase()) ?? lookup.get(c.sourceName.toLowerCase()) ?? "",
  }));
}

async function loadSourceInference() {
  if (!props.source) return;
  sourceTableDdl.value = null;

  if (props.source.kind === "table" && props.source.sourceConnectionId && props.source.sourceTable) {
    try {
      const details = await api.getTableDetails(
        props.source.sourceConnectionId,
        props.source.sourceTable,
        props.source.sourceDatabase ?? undefined,
      );
      sourceTableDdl.value = details.ddl || null;
      if (details.columns.length > 0 && isSameDriver.value) {
        const indexedCols = new Set(
          details.indexes.filter((idx) => !idx.primary).flatMap((idx) => idx.columns),
        );
        inferred.value = details.columns.map((c, idx) => ({
          sourceIndex: idx,
          sourceName: c.name,
          targetName: c.name,
          inferredType: c.dataType,
          nullable: c.nullable,
          sampleValues: [],
        }));
        newColumns.value = details.columns.map((c, idx) => ({
          sourceIndex: idx,
          sourceName: c.name,
          targetName: c.name,
          dataType: c.dataType,
          nullable: c.nullable,
          primaryKey: c.primaryKey,
          indexed: indexedCols.has(c.name),
          include: true,
          autoIncrement: !!c.autoIncrement,
          defaultValue: c.defaultValue ?? null,
          extra: c.extra ?? "",
          comment: c.comment ?? null,
        }));
        autoMatchMappings();
        return;
      }
    } catch {
      // Fallback to row inference below
    }
  }

  let cols = props.source.columns;
  let sampleRows = props.source.rows;

  if (props.source.kind === "table" && props.source.sourceConnectionId && props.source.sourceTable) {
    try {
      const page = await api.fetchTableRows(
        props.source.sourceConnectionId,
        props.source.sourceTable,
        0,
        200,
        props.source.sourceDatabase,
      );
      cols = page.columns;
      sampleRows = page.rows;
    } catch {
      // Fallback to provided columns
    }
  }

  try {
    const res = await api.inferTransferColumns({
      columns: cols,
      rows: sampleRows.slice(0, 200),
      driver: currentDriver.value,
    });
    inferred.value = res;
    newColumns.value = res.map((c) => ({
      sourceIndex: c.sourceIndex,
      sourceName: c.sourceName,
      targetName: c.targetName,
      dataType: c.inferredType,
      nullable: c.nullable,
      primaryKey: false,
      indexed: false,
      include: true,
      autoIncrement: false,
      defaultValue: null,
      extra: "",
      comment: null,
    }));
    autoMatchMappings();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function refreshTargetDatabasesAndTables(cid: string) {
  databases.value = [];
  existingTables.value = [];
  existingColumns.value = [];
  if (!cid) return;
  const dbs = await api.listDatabases(cid);
  databases.value = dbs;
  if (!targetDatabase.value || !dbs.includes(targetDatabase.value)) {
    const connDb = selectedConnection.value?.database;
    targetDatabase.value = connDb && dbs.includes(connDb) ? connDb : dbs[0] || "";
  }
  if (targetDatabase.value) {
    const tbls = await api.listTables(cid, targetDatabase.value);
    existingTables.value = tbls;
  }
}

watch(
  () => props.open,
  async (isOpen) => {
    if (!isOpen || !props.source) return;
    errorMsg.value = null;
    prodConfirmed.value = false;
    activeSubTab.value = "columns";
    strategy.value = "create";
    const nextConnId =
      props.initialTargetConnectionId || props.source.sourceConnectionId || sqlConnections.value[0]?.id || "";
    const sameConn = targetConnectionId.value === nextConnId;
    targetConnectionId.value = nextConnId;
    targetDatabase.value = props.initialTargetDatabase || props.source.sourceDatabase || "";

    const baseName = props.source.sourceTable || "query_export";
    const sameDb =
      props.source.kind === "table" &&
      targetConnectionId.value === props.source.sourceConnectionId &&
      targetDatabase.value === props.source.sourceDatabase;
    targetTableInput.value = sameDb ? `${baseName}_copy` : baseName;
    if (sameConn && nextConnId) {
      try {
        await refreshTargetDatabasesAndTables(nextConnId);
      } catch (err) {
        errorMsg.value = err instanceof Error ? err.message : String(err);
      }
      await loadSourceInference();
    }
  },
);

watch(isCreateStrategy, (isCreate) => {
  if (!isCreate && activeSubTab.value === "ddl") {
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
    if (props.open && props.source) {
      await loadSourceInference();
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
});

watch(targetDatabase, async (db) => {
  existingTables.value = [];
  existingTargetTable.value = "";
  existingColumns.value = [];
  if (!targetConnectionId.value || !db) return;
  try {
    const tbls = await api.listTables(targetConnectionId.value, db);
    existingTables.value = tbls;
    const baseName = props.source?.sourceTable || "query_export";
    const match = tbls.find((t) => t.toLowerCase() === baseName.toLowerCase());
    existingTargetTable.value = match || tbls[0] || "";

    const sameDb =
      props.source?.kind === "table" &&
      targetConnectionId.value === props.source.sourceConnectionId &&
      db === props.source.sourceDatabase;

    if (sameDb) {
      targetTableInput.value = suggestUniqueTableName(`${baseName}_copy`);
      strategy.value = "create";
    } else if (match) {
      targetTableInput.value = match;
      if (strategy.value === "create") {
        strategy.value = "drop_create";
      }
    } else {
      targetTableInput.value = baseName;
      strategy.value = "create";
    }
  } catch {
    existingTables.value = [];
  }
});

watch(targetTableExists, (exists) => {
  if (exists && strategy.value === "create") {
    strategy.value = "drop_create";
  }
});

watch(existingTargetTable, async (tbl) => {
  existingColumns.value = [];
  if (!targetConnectionId.value || !tbl) return;
  try {
    existingColumns.value = await api.listColumns(targetConnectionId.value, tbl, targetDatabase.value || undefined);
    autoMatchMappings();
  } catch {
    existingColumns.value = [];
  }
});

function onTogglePk(col: ExcelNewColumnSpec, checked: boolean) {
  col.primaryKey = checked;
  if (checked) {
    col.nullable = false;
    autoIdPk.value = false;
  }
}

const resolvedTargetTable = computed(() =>
  strategy.value === "create"
    ? targetTableInput.value.trim()
    : strategy.value === "drop_create"
      ? (targetTableInput.value.trim() || existingTargetTable.value.trim())
      : existingTargetTable.value.trim(),
);

const generatedDdl = computed(() => {
  const tbl = resolvedTargetTable.value || "target_table";
  if (isSameDriver.value && cloneSourceDdl.value && sourceTableDdl.value) {
    const qTarget =
      currentDriver.value === "sqlite"
        ? `"${tbl}"`
        : targetDatabase.value
          ? `\`${targetDatabase.value}\`.\`${tbl}\``
          : `\`${tbl}\``;
    return sourceTableDdl.value.replace(
      /^(\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)(?:[`"][^`"]+[`"]\s*\.\s*)?[`"]?[^`"\s(]+[`"]?/i,
      `$1${qTarget}`,
    );
  }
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
    const aiSql = c.autoIncrement && !autoIdPk.value ? (currentDriver.value === "sqlite" ? " AUTOINCREMENT" : " AUTO_INCREMENT") : "";
    const defSql = c.defaultValue != null && !c.autoIncrement ? ` DEFAULT ${c.defaultValue}` : "";
    lines.push(`  ${q} ${c.dataType}${nullSql}${defSql}${aiSql}`);
  }
  if (autoIdPk.value && currentDriver.value !== "sqlite") {
    lines.push("  PRIMARY KEY (`id`)");
  } else if (pkCols.length > 0 && !(autoIdPk.value && currentDriver.value === "sqlite")) {
    const pks = pkCols.map((p) => (currentDriver.value === "sqlite" ? `"${p}"` : `\`${p}\``)).join(", ");
    lines.push(`  PRIMARY KEY (${pks})`);
  }
  const tableRef =
    targetDatabase.value && currentDriver.value !== "sqlite"
      ? `\`${targetDatabase.value}\`.\`${tbl}\``
      : `\`${tbl}\``;
  return `CREATE TABLE ${tableRef} (\n${lines.join(",\n")}\n);`;
});

const canExecute = computed(() => {
  if (!props.source || !targetConnectionId.value || !resolvedTargetTable.value || transferring.value) return false;
  if (strategy.value === "create" && targetTableExists.value) return false;
  if (isTargetProd.value && !prodConfirmed.value) return false;
  if (isCreateStrategy.value) {
    return newColumns.value.some((c) => c.include && c.targetName.trim().length > 0);
  }
  return mappings.value.some((m) => m.targetColumn.trim().length > 0);
});

async function runTransfer() {
  if (!canExecute.value || !props.source) return;
  transferring.value = true;
  errorMsg.value = null;
  try {
    let transferRes;
    if (props.source.kind === "table") {
      transferRes = await api.transferTable({
        sourceConnectionId: props.source.sourceConnectionId!,
        sourceDatabase: props.source.sourceDatabase,
        sourceTable: props.source.sourceTable!,
        targetConnectionId: targetConnectionId.value,
        targetDatabase: targetDatabase.value || undefined,
        targetTable: resolvedTargetTable.value,
        strategy: strategy.value,
        autoIdPk: isCreateStrategy.value ? autoIdPk.value : false,
        batchSize: batchSize.value,
        cloneSourceDdl: isCreateStrategy.value && isSameDriver.value && cloneSourceDdl.value,
        disableForeignKeys: disableForeignKeys.value,
        disableUniqueChecks: disableUniqueChecks.value,
        insertIgnore: insertIgnore.value,
        mode: "background",
        allowDestructive: isTargetProd.value ? prodConfirmed.value : false,
        newColumns: isCreateStrategy.value ? newColumns.value : [],
        mappings: isCreateStrategy.value ? [] : mappings.value,
      });
    } else {
      transferRes = await api.transferRows({
        targetConnectionId: targetConnectionId.value,
        targetDatabase: targetDatabase.value || undefined,
        targetTable: resolvedTargetTable.value,
        strategy: strategy.value,
        autoIdPk: isCreateStrategy.value ? autoIdPk.value : false,
        allowDestructive: isTargetProd.value ? prodConfirmed.value : false,
        columns: props.source.columns,
        rows: props.source.rows,
        newColumns: isCreateStrategy.value ? newColumns.value : [],
        mappings: isCreateStrategy.value ? [] : mappings.value,
      });
    }
    emit("transferred", {
      connectionId: targetConnectionId.value,
      database: targetDatabase.value || undefined,
      tableName: transferRes.tableName,
    });
    emit("close");
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    transferring.value = false;
  }
}
</script>

<template>
  <AppModal :open="open && !!source" aria-label="Transfer table data" @close="emit('close')">
    <div v-if="source" class="w-[94vw] max-w-5xl h-[86vh] dbn-panel border dbn-border rounded-xl shadow-2xl flex flex-col overflow-hidden text-xs">
      <!-- Header -->
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border dbn-elevated flex-shrink-0">
        <div class="flex items-center gap-2.5">
          <Database class="w-4 h-4 dbn-text-info" />
          <div>
            <h2 class="text-sm font-semibold">{{ source.title }}</h2>
            <p class="text-[11px] dbn-muted">
              Transfer into the same database, another database, or a different server with full backup &amp; mapping options.
            </p>
          </div>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <!-- Body -->
      <div class="flex-1 overflow-hidden flex flex-col p-4 gap-3">
        <!-- Target Configuration -->
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2.5 p-3 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
          <div class="lg:col-span-3 space-y-1">
            <label class="text-[11px] dbn-muted uppercase">Target Server / Connection</label>
            <AppSelect v-model="targetConnectionId" :options="connectionOptions" />
          </div>
          <div class="lg:col-span-3 space-y-1">
            <label class="text-[11px] dbn-muted uppercase">Target Database</label>
            <AppSelect v-model="targetDatabase" :options="databaseOptions" />
          </div>
          <div class="lg:col-span-3 space-y-1">
            <label class="text-[11px] dbn-muted uppercase">Transfer Mode</label>
            <AppSelect v-model="strategy" :options="strategyOptions" />
          </div>
          <div class="lg:col-span-3 space-y-1">
            <label class="text-[11px] dbn-muted uppercase">
              {{ strategy === "create" ? "New Table Name" : "Target Table" }}
            </label>
            <input
              v-if="strategy === 'create' || strategy === 'drop_create'"
              v-model="targetTableInput"
              class="w-full rounded border dbn-input px-2.5 py-1.5 text-xs font-mono"
              placeholder="target_table"
            />
            <AppSelect v-else v-model="existingTargetTable" :options="existingTableOptions" />
          </div>
        </div>

        <!-- Intelligent Suggestions Banner -->
        <div
          v-if="isCreateStrategy && targetTableExists"
          class="flex items-center justify-between gap-2 rounded-md border dbn-alert-warning px-3 py-1.5 text-[11px] flex-shrink-0"
        >
          <span>
            Table <strong class="font-mono">{{ targetTableInput }}</strong> already exists in
            <strong class="font-mono">{{ targetDatabase || 'target' }}</strong> — <strong>Create New Table</strong> is disabled.
          </span>
          <div class="flex items-center gap-1.5 flex-shrink-0">
            <button
              type="button"
              class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] hover:opacity-90"
              @click="targetTableInput = suggestedUniqueName; strategy = 'create'"
            >
              Rename to {{ suggestedUniqueName }}
            </button>
            <button
              type="button"
              class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] hover:opacity-90"
              @click="existingTargetTable = existingTables.find((t) => t.toLowerCase() === targetTableInput.trim().toLowerCase()) || existingTargetTable; strategy = 'append'"
            >
              Append Rows
            </button>
            <button
              v-if="currentDriver !== 'clickhouse'"
              type="button"
              class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] hover:opacity-90"
              @click="existingTargetTable = existingTables.find((t) => t.toLowerCase() === targetTableInput.trim().toLowerCase()) || existingTargetTable; strategy = 'replace'"
            >
              Replace (Upsert)
            </button>
          </div>
        </div>
        <div
          v-else-if="!isCreateStrategy && existingColumns.length > 0"
          class="flex items-center justify-between gap-2 rounded-md border dbn-border dbn-elevated px-3 py-1.5 text-[11px] dbn-muted flex-shrink-0"
        >
          <span>
            Auto-matched <strong class="font-mono">{{ matchedColumnCount }} / {{ mappings.length }}</strong> columns to
            <strong class="font-mono">{{ existingTargetTable }}</strong>.
          </span>
        </div>

        <!-- Sub-tabs -->
        <div class="flex items-center justify-between flex-shrink-0">
          <div class="flex items-center gap-1">
            <button
              type="button"
              class="px-3 py-1.5 rounded-md text-xs font-medium border"
              :class="activeSubTab === 'columns' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
              @click="activeSubTab = 'columns'"
            >
              {{ isCreateStrategy ? "Columns & Schema" : "Column Mapping" }}
            </button>
            <button
              v-if="isCreateStrategy"
              type="button"
              class="px-3 py-1.5 rounded-md text-xs font-medium border"
              :class="activeSubTab === 'ddl' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
              @click="activeSubTab = 'ddl'"
            >
              CREATE TABLE SQL
            </button>
          </div>
          <div class="flex items-center gap-3 flex-wrap">
            <AppCheckbox
              v-if="isCreateStrategy && activeSubTab === 'columns' && isSameDriver && sourceTableDdl"
              v-model="cloneSourceDdl"
              label="Clone exact source DDL (unsigned, auto_increment, default, engine, indexes)"
            />
            <AppCheckbox v-if="isCreateStrategy && activeSubTab === 'columns' && !(isSameDriver && cloneSourceDdl && sourceTableDdl)" v-model="autoIdPk" label="Auto-increment 'id' Primary Key" />
            <button
              type="button"
              class="px-2.5 py-1 rounded border text-[11px] transition-colors"
              :class="advancedOpen ? 'dbn-accent-active' : 'dbn-border dbn-elevated hover:opacity-90'"
              @click="advancedOpen = !advancedOpen"
            >
              Advanced Options
            </button>
          </div>
        </div>

        <!-- Collapsible Advanced Options -->
        <div v-if="advancedOpen" class="p-2.5 rounded-lg border dbn-border dbn-elevated flex items-center gap-4 flex-wrap text-[11px] flex-shrink-0">
          <label class="inline-flex items-center gap-1.5 dbn-muted">
            <span>Batch Size</span>
            <input v-model.number="batchSize" type="number" min="50" max="50000" class="w-20 rounded border dbn-input px-2 py-0.5 text-xs font-mono" />
          </label>
          <AppCheckbox v-if="currentDriver !== 'clickhouse'" v-model="disableForeignKeys" label="Disable Foreign Key Checks" />
          <AppCheckbox v-if="currentDriver === 'mariadb' || currentDriver === 'mysql'" v-model="disableUniqueChecks" label="Disable Unique Checks" />
          <AppCheckbox v-if="currentDriver !== 'clickhouse' && strategy !== 'replace'" v-model="insertIgnore" label="INSERT IGNORE (skip duplicate keys)" />
        </div>

        <!-- Columns / Mapping / DDL -->
        <div class="flex-1 overflow-auto rounded-lg border dbn-border">
          <table v-if="activeSubTab === 'columns' && isCreateStrategy" class="w-full text-left border-collapse">
            <thead class="sticky top-0 dbn-elevated border-b dbn-border text-[11px] dbn-muted z-10">
              <tr>
                <th class="px-2.5 py-2 w-10">Use</th>
                <th class="px-2.5 py-2">Source Column</th>
                <th class="px-2.5 py-2 w-48">Target Column</th>
                <th class="px-2.5 py-2 w-44">Data Type</th>
                <th class="px-2.5 py-2 w-14 text-center">Null</th>
                <th class="px-2.5 py-2 w-14 text-center">PK</th>
                <th class="px-2.5 py-2 w-14 text-center">AI</th>
                <th class="px-2.5 py-2 w-14 text-center">Index</th>
                <th class="px-2.5 py-2 w-36">Default / Extra</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="col in newColumns"
                :key="col.sourceIndex"
                class="border-b dbn-border last:border-b-0"
                :class="col.include ? '' : 'opacity-45'"
              >
                <td class="px-2.5 py-2"><AppCheckbox v-model="col.include" /></td>
                <td class="px-2.5 py-2">
                  <div class="font-medium">{{ col.sourceName }}</div>
                  <div class="text-[11px] dbn-muted truncate max-w-[260px]">
                    {{ col.comment || inferred[col.sourceIndex]?.sampleValues.join(" · ") || "" }}
                  </div>
                </td>
                <td class="px-2.5 py-2">
                  <input v-model="col.targetName" :aria-label="`Target column for ${col.sourceName}`" :disabled="!col.include" class="w-full rounded border dbn-input px-2 py-1 text-xs font-mono" />
                </td>
                <td class="px-2.5 py-2">
                  <AppSelect v-model="col.dataType" :options="dataTypeOptions" :disabled="!col.include" />
                </td>
                <td class="px-2.5 py-2 text-center">
                  <div class="inline-flex"><AppCheckbox v-model="col.nullable" :disabled="!col.include || col.primaryKey" /></div>
                </td>
                <td class="px-2.5 py-2 text-center">
                  <div class="inline-flex items-center gap-1">
                    <AppCheckbox :model-value="col.primaryKey" :disabled="!col.include" @update:model-value="onTogglePk(col, $event)" />
                    <KeyRound v-if="col.primaryKey" class="w-3 h-3 dbn-text-warning" />
                  </div>
                </td>
                <td class="px-2.5 py-2 text-center">
                  <div class="inline-flex"><AppCheckbox :model-value="!!col.autoIncrement" :disabled="!col.include" @update:model-value="col.autoIncrement = $event" /></div>
                </td>
                <td class="px-2.5 py-2 text-center">
                  <div class="inline-flex"><AppCheckbox v-model="col.indexed" :disabled="!col.include || col.primaryKey" /></div>
                </td>
                <td class="px-2.5 py-2 text-[11px] font-mono dbn-muted truncate max-w-[160px]" :title="col.extra || col.defaultValue || ''">
                  {{ col.defaultValue ?? '' }} {{ col.extra || '' }}
                </td>
              </tr>
            </tbody>
          </table>

          <table v-else-if="activeSubTab === 'columns' && !isCreateStrategy" class="w-full text-left border-collapse">
            <thead class="sticky top-0 dbn-elevated border-b dbn-border text-[11px] dbn-muted z-10">
              <tr>
                <th class="px-3 py-2">Source Column</th>
                <th class="px-2 py-2 w-8"></th>
                <th class="px-3 py-2 w-72">Target Column</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in mappings" :key="m.sourceIndex" class="border-b dbn-border last:border-b-0">
                <td class="px-3 py-2 font-medium">{{ m.sourceName }}</td>
                <td class="px-2 py-2 dbn-muted"><ArrowRight class="w-3.5 h-3.5" /></td>
                <td class="px-3 py-2"><AppSelect v-model="m.targetColumn" :options="existingColOptions" /></td>
              </tr>
            </tbody>
          </table>

          <pre v-else class="p-3 font-mono text-xs whitespace-pre-wrap">{{ generatedDdl }}</pre>
        </div>

        <div
          v-if="isTargetProd"
          class="flex items-center justify-between gap-2 rounded-md border dbn-alert-error px-3 py-2 flex-shrink-0"
        >
          <span>
            <strong>PRODUCTION TARGET:</strong> Writing to <strong>{{ selectedConnection?.name }}</strong>. Double-check target table &amp; mode.
          </span>
          <AppCheckbox v-model="prodConfirmed" label="Confirm PRODUCTION transfer" />
        </div>

        <div
          v-if="errorMsg"
          class="flex items-center gap-2 rounded-md border dbn-alert-error px-3 py-2 flex-shrink-0"
        >
          <AlertCircle class="w-4 h-4 flex-shrink-0" />
          <span class="truncate">{{ errorMsg }}</span>
        </div>
      </div>

      <!-- Footer -->
      <div class="flex items-center justify-between px-4 py-3 border-t dbn-border dbn-elevated flex-shrink-0">
        <span class="text-[11px] dbn-muted">
          Progress is tracked live in the <strong>Jobs &amp; Transfers</strong> panel.
        </span>
        <div class="flex items-center gap-2">
          <button type="button" class="px-3 py-1.5 rounded border dbn-border dbn-panel" @click="emit('close')">
            Close
          </button>
          <button
            type="button"
            :disabled="!canExecute"
            class="px-4 py-1.5 rounded dbn-accent-btn font-medium disabled:opacity-45"
            @click="runTransfer"
          >
            {{ transferring ? "Transferring..." : "Start Transfer" }}
          </button>
        </div>
      </div>
    </div>
  </AppModal>
</template>
