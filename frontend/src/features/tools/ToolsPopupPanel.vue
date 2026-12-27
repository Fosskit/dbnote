<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import {
  Archive,
  ArrowDown,
  ArrowRightLeft,
  ArrowUp,
  CheckCircle2,
  Clock,
  Copy,
  DatabaseBackup,
  Download,
  FileUp,
  ListOrdered,
  Loader2,
  Play,
  Plus,
  Save,
  Trash2,
  Wrench,
  X,
  Zap,
} from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppModal from "@/components/ui/AppModal.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import BackupDumpBuilder, { type BackupDumpConfig } from "@/features/tools/BackupDumpBuilder.vue";
import SchedulePicker from "@/features/tools/SchedulePicker.vue";
import {
  api,
  type AutoExecuteConfig,
  type ConnectionConfig,
  type ExecutionMode,
  type SavedTask,
  type TaskKind,
  type TaskList,
  type TaskListStep,
  type ToolRunResult,
  type TransferStrategy,
} from "@/lib/api";

const props = defineProps<{
  open: boolean;
  connections: ConnectionConfig[];
  initialConnectionId?: string;
  draftJob?: { kind: TaskKind; title: string; config: Record<string, unknown> } | null;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "job-started", jobId?: string): void;
  (e: "open-import-dialog"): void;
}>();

type MainTab = "tools" | "tasks" | "task-lists";
const mainTab = ref<MainTab>("tools");
const activeTool = ref<TaskKind>("transfer");

// Shared connection/database/table helpers
const sqlConnections = computed(() => props.connections.filter((c) => c.driver !== "redis"));
const connectionOptions = computed<SelectOption<string>[]>(() =>
  sqlConnections.value.map((c) => ({ value: c.id, label: c.name, hint: `${c.driver} (${c.environment})` })),
);

const srcConnId = ref("");
const srcDb = ref("");
const srcDbs = ref<string[]>([]);
const srcTables = ref<string[]>([]);
const tableFilter = ref("");
const selectedTables = ref<string[]>([]);
const loadingTables = ref(false);

const tgtConnId = ref("");
const tgtDb = ref("");
const tgtDbs = ref<string[]>([]);

// Transfer options
const transferStrategy = ref<TransferStrategy>("create");
const tablePrefix = ref("");
const batchSize = ref(500);
const transferAdvancedOpen = ref(false);
const transferDisableFk = ref(false);
const transferDisableUnique = ref(false);
const transferInsertIgnore = ref(false);
const allowProdDestructive = ref(false);

// Export options
const exportFormat = ref<"csv" | "json" | "xlsx" | "sql">("csv");
const exportSql = ref("");
const exportOutputPath = ref("exports/export.csv");
const exportIncludeHeaders = ref(true);

// Import options
const importMode = ref<"sql" | "excel">("sql");
const importFilePath = ref("");
const importTargetTable = ref("");
const importAutoIdPk = ref(false);
const sqlImportDisableFk = ref(true);
const sqlImportContinueOnError = ref(false);
const hasDesktopFilePicker = computed(() =>
  Boolean((window as unknown as { pywebview?: { api?: { pick_file?: unknown } } }).pywebview?.api?.pick_file),
);

async function browseImportFile() {
  const picker = (window as unknown as {
    pywebview?: { api?: { pick_file?: (types?: string[]) => Promise<string | null> } };
  }).pywebview?.api?.pick_file;
  if (!picker) return;
  const filters =
    importMode.value === "sql"
      ? ["SQL Backups (*.sql;*.gz;*.zip)", "All files (*.*)"]
      : ["Spreadsheets (*.xlsx;*.csv)", "All files (*.*)"];
  const picked = await picker(filters);
  if (picked) importFilePath.value = picked;
}

// Backup & Dump options (rich multi-DB + per-DB table config)
const backupConfig = ref<BackupDumpConfig>({
  connectionId: "",
  databases: [],
  outputPath: "backups/backup.zip",
  outputMode: "single_file",
  compression: "zip",
  addTimestamp: true,
  includeCreateDatabase: true,
  includeSchema: true,
  includeData: true,
  dropBeforeCreate: true,
  ifNotExists: false,
  includeIndexes: true,
  includeTriggers: true,
  includeViews: true,
  includeRoutines: false,
  includeEvents: false,
  disableForeignKeys: true,
  singleTransaction: true,
  lockTables: false,
  insertMode: "extended",
  insertBatchSize: 200,
  completeInserts: true,
  hexBlob: true,
});

const dumpConfig = ref<BackupDumpConfig>({
  connectionId: "",
  databases: [],
  outputPath: "dumps/dump.sql",
  outputMode: "single_file",
  compression: "none",
  addTimestamp: false,
  includeCreateDatabase: true,
  includeSchema: true,
  includeData: true,
  dropBeforeCreate: true,
  ifNotExists: false,
  includeIndexes: true,
  includeTriggers: true,
  includeViews: true,
  includeRoutines: false,
  includeEvents: false,
  disableForeignKeys: true,
  singleTransaction: false,
  lockTables: false,
  insertMode: "extended",
  insertBatchSize: 200,
  completeInserts: true,
  hexBlob: true,
});

function defaultSchedule(): AutoExecuteConfig {
  return {
    enabled: false,
    scheduleType: "manual",
    intervalMinutes: 60,
    hour: 2,
    minute: 0,
    daysOfWeek: [1, 3, 5],
    daysOfMonth: [1],
    cronExpression: "0 2 * * *",
  };
}

// Save / Execution controls
const execMode = ref<ExecutionMode>("background");
const saveTaskOpen = ref(false);
const editingTaskId = ref<string | null>(null);
const taskName = ref("");
const taskDesc = ref("");
const taskAutoExecute = ref<AutoExecuteConfig>(defaultSchedule());

// Saved Tasks & Task Lists state
const savedTasks = ref<SavedTask[]>([]);
const taskLists = ref<TaskList[]>([]);
const running = ref(false);
const runResult = ref<ToolRunResult | null>(null);
const errorMsg = ref<string | null>(null);

// Task List builder state
const editingListId = ref<string | null>(null);
const listName = ref("");
const listDesc = ref("");
const listStopOnError = ref(true);
const listExecMode = ref<ExecutionMode>("background");
const listAutoExecute = ref<AutoExecuteConfig>(defaultSchedule());
const listSteps = ref<TaskListStep[]>([]);
const addStepTaskId = ref("");

const strategyOptions: SelectOption<TransferStrategy>[] = [
  { value: "create", label: "Create New Table" },
  { value: "drop_create", label: "Drop + Create (Backup First)" },
  { value: "append", label: "Append Rows" },
  { value: "truncate_insert", label: "Truncate + Insert" },
  { value: "replace", label: "Replace / Upsert" },
];

const formatOptions: SelectOption<"csv" | "json" | "xlsx" | "sql">[] = [
  { value: "csv", label: "CSV (.csv)" },
  { value: "json", label: "JSON (.json)" },
  { value: "xlsx", label: "Excel (.xlsx)" },
  { value: "sql", label: "SQL Inserts (.sql)" },
];

const execModeOptions: SelectOption<ExecutionMode>[] = [
  { value: "background", label: "Background (Floating Panel)" },
  { value: "realtime", label: "Real-time (Wait for Result)" },
];

const hydrating = ref(false);

const srcDbOptions = computed<SelectOption<string>[]>(() => srcDbs.value.map((d) => ({ value: d, label: d })));
const tgtDbOptions = computed<SelectOption<string>[]>(() => tgtDbs.value.map((d) => ({ value: d, label: d })));
const taskSelectOptions = computed<SelectOption<string>[]>(() =>
  savedTasks.value.map((t) => ({ value: t.id, label: t.name, hint: t.kind.toUpperCase() })),
);

const filteredTables = computed(() => {
  const q = tableFilter.value.trim().toLowerCase();
  if (!q) return srcTables.value;
  return srcTables.value.filter((t) => t.toLowerCase().includes(q));
});

const isTargetProd = computed(() => {
  const cid = activeTool.value === "transfer" || activeTool.value === "import" ? tgtConnId.value : srcConnId.value;
  const conn = sqlConnections.value.find((c) => c.id === cid);
  return conn?.environment === "prod" && (activeTool.value === "transfer" || activeTool.value === "import");
});

let srcDbLoadSeq = 0;
let srcTableLoadSeq = 0;
let tgtDbLoadSeq = 0;

async function loadSrcDatabases(preferredDb?: string) {
  const seq = ++srcDbLoadSeq;
  srcDbs.value = [];
  srcDb.value = "";
  srcTables.value = [];
  selectedTables.value = [];
  if (!srcConnId.value) return;
  try {
    const list = await api.listDatabases(srcConnId.value);
    if (seq !== srcDbLoadSeq) return;
    srcDbs.value = list;
    const conn = sqlConnections.value.find((c) => c.id === srcConnId.value);
    if (preferredDb && (list.includes(preferredDb) || list.length === 0)) {
      srcDb.value = preferredDb;
    } else {
      srcDb.value = conn?.database && list.includes(conn.database) ? conn.database : (list[0] ?? "");
    }
  } catch {
    if (seq !== srcDbLoadSeq) return;
    srcDbs.value = [];
    if (preferredDb) srcDb.value = preferredDb;
  }
}

async function loadSrcTables() {
  const seq = ++srcTableLoadSeq;
  srcTables.value = [];
  selectedTables.value = [];
  if (!srcConnId.value) return;
  loadingTables.value = true;
  try {
    const list = await api.listTables(srcConnId.value, srcDb.value || undefined);
    if (seq !== srcTableLoadSeq) return;
    srcTables.value = list;
  } catch {
    if (seq !== srcTableLoadSeq) return;
    srcTables.value = [];
  } finally {
    if (seq === srcTableLoadSeq) loadingTables.value = false;
  }
}

async function loadTgtDatabases(preferredDb?: string) {
  const seq = ++tgtDbLoadSeq;
  tgtDbs.value = [];
  tgtDb.value = "";
  if (!tgtConnId.value) return;
  try {
    const list = await api.listDatabases(tgtConnId.value);
    if (seq !== tgtDbLoadSeq) return;
    tgtDbs.value = list;
    const conn = sqlConnections.value.find((c) => c.id === tgtConnId.value);
    if (preferredDb && (list.includes(preferredDb) || list.length === 0)) {
      tgtDb.value = preferredDb;
    } else {
      tgtDb.value = conn?.database && list.includes(conn.database) ? conn.database : (list[0] ?? "");
    }
  } catch {
    if (seq !== tgtDbLoadSeq) return;
    tgtDbs.value = [];
    if (preferredDb) tgtDb.value = preferredDb;
  }
}

async function refreshTasksAndLists() {
  try {
    const [tasks, lists] = await Promise.all([api.listTasks(), api.listTaskLists()]);
    savedTasks.value = tasks;
    taskLists.value = lists;
  } catch {
    // ignore
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return;
    errorMsg.value = null;
    runResult.value = null;
    allowProdDestructive.value = false;
    if (props.draftJob) {
      void applyConfigToEditor(props.draftJob.kind, props.draftJob.config);
      editingTaskId.value = null;
      taskName.value = props.draftJob.title;
      taskDesc.value = "";
      saveTaskOpen.value = true;
      mainTab.value = "tools";
    } else {
      if (!srcConnId.value) {
        srcConnId.value = props.initialConnectionId || sqlConnections.value[0]?.id || "";
      }
      if (!tgtConnId.value) {
        tgtConnId.value = sqlConnections.value[0]?.id || "";
      }
      if (!backupConfig.value.connectionId) {
        backupConfig.value.connectionId = props.initialConnectionId || sqlConnections.value[0]?.id || "";
      }
      if (!dumpConfig.value.connectionId) {
        dumpConfig.value.connectionId = props.initialConnectionId || sqlConnections.value[0]?.id || "";
      }
    }
    void refreshTasksAndLists();
  },
  { immediate: true },
);

watch(srcConnId, () => {
  if (hydrating.value) return;
  void loadSrcDatabases();
});
watch([srcConnId, srcDb], () => {
  if (hydrating.value) return;
  void loadSrcTables();
});
watch(tgtConnId, () => {
  allowProdDestructive.value = false;
  if (hydrating.value) return;
  void loadTgtDatabases();
});

function toggleTable(tbl: string, checked: boolean) {
  if (checked) {
    if (!selectedTables.value.includes(tbl)) selectedTables.value = [...selectedTables.value, tbl];
  } else {
    selectedTables.value = selectedTables.value.filter((t) => t !== tbl);
  }
}

function selectAllFiltered() {
  const merged = new Set([...selectedTables.value, ...filteredTables.value]);
  selectedTables.value = Array.from(merged);
}

function clearSelectedTables() {
  selectedTables.value = [];
}

function buildCurrentConfig(): Record<string, unknown> {
  if (activeTool.value === "transfer") {
    return {
      sourceConnectionId: srcConnId.value,
      sourceDatabase: srcDb.value || undefined,
      tables: [...selectedTables.value],
      targetConnectionId: tgtConnId.value,
      targetDatabase: tgtDb.value || undefined,
      strategy: transferStrategy.value,
      tablePrefix: tablePrefix.value.trim(),
      batchSize: batchSize.value,
      disableForeignKeys: transferDisableFk.value,
      disableUniqueChecks: transferDisableUnique.value,
      insertIgnore: transferInsertIgnore.value,
      allowDestructive: allowProdDestructive.value,
      mode: execMode.value,
    };
  }
  if (activeTool.value === "export") {
    return {
      connectionId: srcConnId.value,
      database: srcDb.value || undefined,
      tables: [...selectedTables.value],
      sql: exportSql.value.trim() || undefined,
      format: exportFormat.value,
      outputPath: exportOutputPath.value.trim(),
      includeHeaders: exportIncludeHeaders.value,
      mode: execMode.value,
    };
  }
  if (activeTool.value === "import") {
    if (importMode.value === "sql") {
      return {
        importMode: "sql",
        filePath: importFilePath.value.trim(),
        targetConnectionId: tgtConnId.value,
        targetDatabase: tgtDb.value || undefined,
        disableForeignKeys: sqlImportDisableFk.value,
        continueOnError: sqlImportContinueOnError.value,
        allowDestructive: allowProdDestructive.value,
        mode: execMode.value,
      };
    }
    return {
      importMode: "excel",
      filePath: importFilePath.value.trim(),
      targetConnectionId: tgtConnId.value,
      targetDatabase: tgtDb.value || undefined,
      targetTable: importTargetTable.value.trim(),
      strategy: transferStrategy.value,
      autoIdPk: importAutoIdPk.value,
      batchSize: batchSize.value,
    };
  }
  if (activeTool.value === "backup") {
    return {
      ...backupConfig.value,
      tables: [],
      compressZip: backupConfig.value.compression === "zip",
      mode: execMode.value,
    };
  }
  return {
    ...dumpConfig.value,
    tables: [],
    dropTable: dumpConfig.value.dropBeforeCreate,
    createTable: dumpConfig.value.includeSchema,
    mode: execMode.value,
  };
}

async function runActiveTool() {
  errorMsg.value = null;
  runResult.value = null;
  if (isTargetProd.value && !allowProdDestructive.value) {
    errorMsg.value = "Target connection is Production. Check the confirmation box before running.";
    return;
  }
  running.value = true;
  try {
    let res: ToolRunResult;
    if (activeTool.value === "transfer") {
      res = await api.runMultiTransfer({
        sourceConnectionId: srcConnId.value,
        sourceDatabase: srcDb.value || undefined,
        tables: selectedTables.value,
        targetConnectionId: tgtConnId.value,
        targetDatabase: tgtDb.value || undefined,
        strategy: transferStrategy.value,
        tablePrefix: tablePrefix.value.trim(),
        batchSize: batchSize.value,
        disableForeignKeys: transferDisableFk.value,
        disableUniqueChecks: transferDisableUnique.value,
        insertIgnore: transferInsertIgnore.value,
        allowDestructive: allowProdDestructive.value,
        mode: execMode.value,
      });
    } else if (activeTool.value === "export") {
      res = await api.runExportTool({
        connectionId: srcConnId.value,
        database: srcDb.value || undefined,
        tables: selectedTables.value,
        sql: exportSql.value.trim() || undefined,
        format: exportFormat.value,
        outputPath: exportOutputPath.value.trim(),
        includeHeaders: exportIncludeHeaders.value,
        mode: execMode.value,
      });
    } else if (activeTool.value === "backup") {
      res = await api.runBackupTool({
        ...backupConfig.value,
        tables: [],
        compressZip: backupConfig.value.compression === "zip",
        mode: execMode.value,
      });
    } else if (activeTool.value === "dump") {
      res = await api.runDumpTool({
        ...dumpConfig.value,
        tables: [],
        dropTable: dumpConfig.value.dropBeforeCreate,
        createTable: dumpConfig.value.includeSchema,
        mode: execMode.value,
      });
    } else if (importMode.value === "sql") {
      res = await api.runSqlImport({
        connectionId: tgtConnId.value,
        database: tgtDb.value || undefined,
        filePath: importFilePath.value.trim(),
        continueOnError: sqlImportContinueOnError.value,
        disableForeignKeys: sqlImportDisableFk.value,
        allowDestructive: allowProdDestructive.value,
        mode: execMode.value,
      });
    } else {
      const created = await api.createTask({
        name: `Quick Import ${importTargetTable.value || "table"}`,
        kind: "import",
        config: buildCurrentConfig(),
        executionMode: execMode.value,
      });
      try {
        res = await api.runTask(created.id, { mode: execMode.value, allowDestructive: allowProdDestructive.value });
      } finally {
        await api.deleteTask(created.id).catch(() => undefined);
      }
    }
    runResult.value = res;
    if (execMode.value === "background") {
      emit("job-started", res.jobId);
      emit("close");
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    running.value = false;
  }
}

async function saveCurrentAsTask() {
  if (!taskName.value.trim()) {
    errorMsg.value = "Enter a task name.";
    return;
  }
  errorMsg.value = null;
  const autoExecute: AutoExecuteConfig = {
    ...defaultSchedule(),
    ...taskAutoExecute.value,
    scheduleType: taskAutoExecute.value.enabled ? taskAutoExecute.value.scheduleType : "manual",
  };
  try {
    if (editingTaskId.value) {
      await api.updateTask(editingTaskId.value, {
        name: taskName.value.trim(),
        description: taskDesc.value.trim(),
        config: buildCurrentConfig(),
        executionMode: execMode.value,
        autoExecute,
      });
    } else {
      await api.createTask({
        name: taskName.value.trim(),
        kind: activeTool.value,
        description: taskDesc.value.trim(),
        config: buildCurrentConfig(),
        executionMode: execMode.value,
        autoExecute,
      });
    }
    saveTaskOpen.value = false;
    editingTaskId.value = null;
    taskName.value = "";
    taskDesc.value = "";
    await refreshTasksAndLists();
    mainTab.value = "tasks";
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

function buildBackupDraft(base: BackupDumpConfig, c: Record<string, unknown>): BackupDumpConfig {
  const { database: singularDb, tables: singularTables, ...rest } = c;
  const next: BackupDumpConfig = { ...base, ...(rest as Partial<BackupDumpConfig>) };
  if (Array.isArray(c.databases) && c.databases.length > 0) {
    next.databases = c.databases as BackupDumpConfig["databases"];
  } else if (typeof singularDb === "string" && singularDb) {
    const tbls = Array.isArray(singularTables) ? singularTables.map(String) : [];
    next.databases = [{ database: singularDb, allTables: tbls.length === 0, tables: tbls }];
  } else {
    next.databases = [];
  }
  return next;
}

async function applyConfigToEditor(kind: TaskKind, c: Record<string, unknown>) {
  hydrating.value = true;
  try {
    activeTool.value = kind;
    const nextSrc = c.sourceConnectionId ? String(c.sourceConnectionId) : c.connectionId ? String(c.connectionId) : "";
    const nextSrcDb = c.sourceDatabase ? String(c.sourceDatabase) : c.database ? String(c.database) : "";
    if (nextSrc) {
      srcConnId.value = nextSrc;
      await loadSrcDatabases(nextSrcDb || undefined);
    } else if (nextSrcDb) {
      srcDb.value = nextSrcDb;
    }
    if (c.targetConnectionId) {
      tgtConnId.value = String(c.targetConnectionId);
      await loadTgtDatabases(c.targetDatabase ? String(c.targetDatabase) : undefined);
    }
    if (nextSrc || nextSrcDb) {
      await loadSrcTables();
    }
    if (c.targetDatabase) tgtDb.value = String(c.targetDatabase);
    if (c.strategy) transferStrategy.value = String(c.strategy) as TransferStrategy;
    if (c.batchSize) batchSize.value = Number(c.batchSize);
    if (typeof c.tablePrefix === "string") tablePrefix.value = c.tablePrefix;
    if (typeof c.disableForeignKeys === "boolean") transferDisableFk.value = c.disableForeignKeys;
    if (typeof c.disableUniqueChecks === "boolean") transferDisableUnique.value = c.disableUniqueChecks;
    if (typeof c.insertIgnore === "boolean") transferInsertIgnore.value = c.insertIgnore;
    selectedTables.value = Array.isArray(c.tables) ? c.tables.map(String) : [];
    if (kind === "export") {
      if (c.outputPath) exportOutputPath.value = String(c.outputPath);
      if (c.format) exportFormat.value = String(c.format) as "csv" | "json" | "xlsx" | "sql";
      exportSql.value = typeof c.sql === "string" ? c.sql : "";
      if (typeof c.includeHeaders === "boolean") exportIncludeHeaders.value = c.includeHeaders;
    }
    if (kind === "import") {
      const fp = c.filePath ? String(c.filePath) : "";
      importFilePath.value = fp;
      if (c.importMode === "sql" || /\.(sql|gz|zip)$/i.test(fp)) {
        importMode.value = "sql";
      } else if (c.importMode === "excel" || c.targetTable) {
        importMode.value = "excel";
      } else {
        importMode.value = "sql";
      }
      if (typeof c.disableForeignKeys === "boolean") sqlImportDisableFk.value = c.disableForeignKeys;
      if (typeof c.continueOnError === "boolean") sqlImportContinueOnError.value = c.continueOnError;
      if (c.targetTable) importTargetTable.value = String(c.targetTable);
      if (typeof c.autoIdPk === "boolean") importAutoIdPk.value = c.autoIdPk;
    }
    if (kind === "backup") {
      backupConfig.value = buildBackupDraft(backupConfig.value, c);
    }
    if (kind === "dump") {
      dumpConfig.value = buildBackupDraft(dumpConfig.value, c);
    }
  } finally {
    await nextTick();
    hydrating.value = false;
  }
}

function loadTaskIntoEditor(task: SavedTask) {
  editingTaskId.value = task.id;
  taskName.value = task.name;
  taskDesc.value = task.description;
  execMode.value = task.executionMode;
  taskAutoExecute.value = { ...defaultSchedule(), ...task.autoExecute };
  void applyConfigToEditor(task.kind, task.config || {});
  saveTaskOpen.value = true;
  mainTab.value = "tools";
}

async function runSavedTask(task: SavedTask, mode: ExecutionMode, allowDestructive = false) {
  errorMsg.value = null;
  runResult.value = null;
  running.value = true;
  try {
    const res = await api.runTask(task.id, { mode, allowDestructive });
    runResult.value = res;
    if (mode === "background") {
      emit("job-started", res.jobId);
      emit("close");
    }
    await refreshTasksAndLists();
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    if (!allowDestructive && msg.toLowerCase().includes("production")) {
      if (window.confirm(`${msg}\n\nRun this Production task anyway?`)) {
        running.value = false;
        return runSavedTask(task, mode, true);
      }
    }
    errorMsg.value = msg;
  } finally {
    running.value = false;
  }
}

function formatScheduleBadge(cfg: AutoExecuteConfig): string {
  const pad = (n?: number) => String(n ?? 0).padStart(2, "0");
  if (cfg.scheduleType === "startup") return "Startup";
  if (cfg.scheduleType === "interval") return `Every ${cfg.intervalMinutes}m`;
  if (cfg.scheduleType === "daily") return `Daily ${pad(cfg.hour)}:${pad(cfg.minute)}`;
  if (cfg.scheduleType === "weekly") return `Weekly ${pad(cfg.hour)}:${pad(cfg.minute)}`;
  if (cfg.scheduleType === "monthly") return `Monthly ${pad(cfg.hour)}:${pad(cfg.minute)}`;
  if (cfg.scheduleType === "cron") return `Cron: ${cfg.cronExpression || "* * * * *"}`;
  return cfg.scheduleType;
}

async function duplicateSavedTask(task: SavedTask) {
  errorMsg.value = null;
  try {
    await api.createTask({
      name: `${task.name} (Copy)`,
      kind: task.kind,
      description: task.description,
      config: task.config,
      executionMode: task.executionMode,
      autoExecute: { ...task.autoExecute, enabled: false },
    });
    await refreshTasksAndLists();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function removeSavedTask(id: string) {
  errorMsg.value = null;
  try {
    await api.deleteTask(id);
    await refreshTasksAndLists();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

// Task List builders
function resetListBuilder() {
  editingListId.value = null;
  listName.value = "";
  listDesc.value = "";
  listStopOnError.value = true;
  listExecMode.value = "background";
  listAutoExecute.value = defaultSchedule();
  listSteps.value = [];
}

function editTaskList(tl: TaskList) {
  editingListId.value = tl.id;
  listName.value = tl.name;
  listDesc.value = tl.description;
  listStopOnError.value = tl.stopOnError;
  listExecMode.value = tl.executionMode;
  listAutoExecute.value = { ...defaultSchedule(), ...tl.autoExecute };
  listSteps.value = tl.steps.map((s, idx) => ({ ...s, order: idx }));
}

function addStepToList() {
  if (!addStepTaskId.value) return;
  listSteps.value = [
    ...listSteps.value,
    { taskId: addStepTaskId.value, enabled: true, order: listSteps.value.length },
  ];
  addStepTaskId.value = "";
}

function moveStep(idx: number, delta: -1 | 1) {
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= listSteps.value.length) return;
  const copy = [...listSteps.value];
  const [item] = copy.splice(idx, 1);
  copy.splice(nextIdx, 0, item);
  listSteps.value = copy.map((s, i) => ({ ...s, order: i }));
}

function removeStep(idx: number) {
  listSteps.value = listSteps.value.filter((_, i) => i !== idx).map((s, i) => ({ ...s, order: i }));
}

async function saveTaskList() {
  if (!listName.value.trim()) {
    errorMsg.value = "Enter a task list name.";
    return;
  }
  const autoExecute: AutoExecuteConfig = {
    ...defaultSchedule(),
    ...listAutoExecute.value,
    scheduleType: listAutoExecute.value.enabled ? listAutoExecute.value.scheduleType : "manual",
  };
  const payload = {
    name: listName.value.trim(),
    description: listDesc.value.trim(),
    stopOnError: listStopOnError.value,
    executionMode: listExecMode.value,
    autoExecute,
    steps: listSteps.value.map((s, i) => ({ ...s, order: i })),
  };
  errorMsg.value = null;
  try {
    if (editingListId.value) {
      await api.updateTaskList(editingListId.value, payload);
    } else {
      await api.createTaskList(payload);
    }
    resetListBuilder();
    await refreshTasksAndLists();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function runList(tl: TaskList, mode: ExecutionMode, allowDestructive = false) {
  errorMsg.value = null;
  runResult.value = null;
  running.value = true;
  try {
    const res = await api.runTaskList(tl.id, { mode, allowDestructive });
    runResult.value = res;
    if (mode === "background") {
      emit("job-started", res.jobId);
      emit("close");
    }
    await refreshTasksAndLists();
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    if (!allowDestructive && msg.toLowerCase().includes("production")) {
      if (window.confirm(`${msg}\n\nRun this Production task list anyway?`)) {
        running.value = false;
        return runList(tl, mode, true);
      }
    }
    errorMsg.value = msg;
  } finally {
    running.value = false;
  }
}

async function removeTaskList(id: string) {
  errorMsg.value = null;
  try {
    await api.deleteTaskList(id);
    await refreshTasksAndLists();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

function taskTitle(taskId: string): string {
  return savedTasks.value.find((t) => t.id === taskId)?.name ?? taskId;
}
</script>

<template>
  <AppModal :open="open" aria-label="Tools and automation hub" @close="emit('close')">
    <div class="w-full max-w-6xl h-[86vh] rounded-xl border dbn-border dbn-panel shadow-2xl flex flex-col overflow-hidden text-xs">
      <!-- Top Header -->
      <header class="px-4 py-2.5 border-b dbn-border dbn-elevated flex flex-wrap items-center justify-between gap-2 flex-shrink-0">
        <div class="flex flex-wrap items-center gap-3">
          <Wrench class="w-4 h-4 dbn-text-info" />
          <span class="font-semibold text-sm">Tools &amp; Automation Hub</span>
          <div class="flex flex-wrap items-center gap-1 ml-0 sm:ml-2">
            <button
              type="button"
              class="px-2.5 py-1 rounded text-xs flex items-center gap-1.5 border transition-colors"
              :class="mainTab === 'tools' ? 'dbn-accent-active font-medium' : 'border-transparent dbn-muted hover:opacity-90'"
              @click="mainTab = 'tools'"
            >
              <ArrowRightLeft class="w-3.5 h-3.5" /> Tools
            </button>
            <button
              type="button"
              class="px-2.5 py-1 rounded text-xs flex items-center gap-1.5 border transition-colors"
              :class="mainTab === 'tasks' ? 'dbn-accent-active font-medium' : 'border-transparent dbn-muted hover:opacity-90'"
              @click="mainTab = 'tasks'; refreshTasksAndLists()"
            >
              <Zap class="w-3.5 h-3.5" /> Saved Tasks ({{ savedTasks.length }})
            </button>
            <button
              type="button"
              class="px-2.5 py-1 rounded text-xs flex items-center gap-1.5 border transition-colors"
              :class="mainTab === 'task-lists' ? 'dbn-accent-active font-medium' : 'border-transparent dbn-muted hover:opacity-90'"
              @click="mainTab = 'task-lists'; refreshTasksAndLists()"
            >
              <ListOrdered class="w-3.5 h-3.5" /> Task Lists ({{ taskLists.length }})
            </button>
          </div>
        </div>
        <button type="button" aria-label="Close tools hub" class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:opacity-100" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </header>

      <!-- Status / Error Banner (Flush) -->
      <div
        v-if="errorMsg"
        class="px-4 py-1.5 border-b dbn-alert-error flex items-center justify-between gap-2 flex-shrink-0"
      >
        <span class="truncate">{{ errorMsg }}</span>
        <button type="button" aria-label="Dismiss error message" class="w-6 h-6 flex items-center justify-center hover:opacity-80" @click="errorMsg = null"><X class="w-3.5 h-3.5" /></button>
      </div>
      <div
        v-else-if="runResult"
        class="px-4 py-1.5 border-b dbn-alert-success flex items-center justify-between gap-2 flex-shrink-0"
      >
        <span class="flex items-center gap-1.5 truncate">
          <CheckCircle2 class="w-3.5 h-3.5 flex-shrink-0" />
          {{ runResult.message }}
        </span>
        <button type="button" aria-label="Dismiss status message" class="w-6 h-6 flex items-center justify-center hover:opacity-80" @click="runResult = null"><X class="w-3.5 h-3.5" /></button>
      </div>

      <!-- TAB 1: TOOLS -->
      <div v-if="mainTab === 'tools'" class="flex-1 flex flex-col md:flex-row min-h-0 overflow-hidden">
        <!-- Tool Selector Rail -->
        <aside class="w-full md:w-44 border-b md:border-b-0 md:border-r dbn-border dbn-elevated p-2 flex md:flex-col gap-1 overflow-x-auto md:overflow-x-visible flex-shrink-0">
          <button
            v-for="item in [
              { id: 'transfer', label: 'Data Transfer', icon: ArrowRightLeft },
              { id: 'export', label: 'Export', icon: Download },
              { id: 'import', label: 'Import', icon: FileUp },
              { id: 'backup', label: 'Backup', icon: DatabaseBackup },
              { id: 'dump', label: 'SQL Dump', icon: Archive },
            ]"
            :key="item.id"
            type="button"
            class="w-auto md:w-full whitespace-nowrap px-2.5 py-2 rounded-lg flex items-center gap-2 border text-left transition-colors"
            :class="activeTool === item.id ? 'dbn-accent-active font-medium' : 'border-transparent dbn-muted hover:opacity-90'"
            @click="activeTool = item.id as TaskKind"
          >
            <component :is="item.icon" class="w-3.5 h-3.5 flex-shrink-0" />
            <span>{{ item.label }}</span>
          </button>
        </aside>

        <!-- Tool Configuration Body -->
        <div class="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
          <div class="flex-1 overflow-y-auto p-4 space-y-4">
            <!-- Source Server / DB (Transfer & Export only; Import/Backup/Dump use their own) -->
            <div v-if="activeTool === 'transfer' || activeTool === 'export'" class="grid grid-cols-2 gap-3">
              <div>
                <label class="block text-[11px] dbn-muted mb-1">Source Server</label>
                <AppSelect v-model="srcConnId" :options="connectionOptions" placeholder="Select source server..." />
              </div>
              <div>
                <label class="block text-[11px] dbn-muted mb-1">Source Database</label>
                <AppSelect v-model="srcDb" :options="srcDbOptions" placeholder="Default database" />
              </div>
            </div>

            <!-- Multi-table picker (Transfer & Export) -->
            <div v-if="activeTool === 'transfer' || activeTool === 'export'" class="rounded-lg border dbn-border dbn-elevated p-3 space-y-2">
              <div class="flex items-center justify-between gap-2">
                <span class="font-medium">
                  Tables ({{ selectedTables.length }} selected)
                </span>
                <div class="flex items-center gap-2">
                  <input
                    v-model="tableFilter"
                    type="text"
                    placeholder="Filter tables..."
                    class="px-2 py-1 rounded border dbn-border dbn-input text-[11px] w-44"
                  />
                  <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel text-[11px]" @click="selectAllFiltered">
                    Select All
                  </button>
                  <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel text-[11px]" @click="clearSelectedTables">
                    Clear
                  </button>
                </div>
              </div>
              <div v-if="loadingTables" class="dbn-muted py-2">Loading tables...</div>
              <div v-else class="max-h-40 overflow-y-auto grid grid-cols-3 gap-1.5 pt-1">
                <AppCheckbox
                  v-for="tbl in filteredTables"
                  :key="tbl"
                  :model-value="selectedTables.includes(tbl)"
                  :label="tbl"
                  @update:model-value="toggleTable(tbl, $event)"
                />
              </div>
            </div>

            <!-- DATA TRANSFER TARGET -->
            <template v-if="activeTool === 'transfer'">
              <div class="grid grid-cols-2 gap-3">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Target Server</label>
                  <AppSelect v-model="tgtConnId" :options="connectionOptions" placeholder="Select target server..." />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Target Database</label>
                  <AppSelect v-model="tgtDb" :options="tgtDbOptions" placeholder="Default database" />
                </div>
              </div>
              <div class="grid grid-cols-3 gap-3">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Strategy</label>
                  <AppSelect v-model="transferStrategy" :options="strategyOptions" />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Target Table Prefix (optional)</label>
                  <input v-model="tablePrefix" type="text" placeholder="e.g. copy_" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Batch Size</label>
                  <input v-model.number="batchSize" type="number" min="50" max="50000" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
                </div>
              </div>
              <div class="space-y-2">
                <button
                  type="button"
                  class="px-2.5 py-1 rounded border text-[11px] transition-colors"
                  :class="transferAdvancedOpen ? 'dbn-accent-active' : 'dbn-border dbn-elevated hover:opacity-90'"
                  @click="transferAdvancedOpen = !transferAdvancedOpen"
                >
                  Advanced Options
                </button>
                <div v-if="transferAdvancedOpen" class="p-2.5 rounded-lg border dbn-border dbn-elevated flex items-center gap-4 flex-wrap text-[11px]">
                  <AppCheckbox v-model="transferDisableFk" label="Disable Foreign Key Checks" />
                  <AppCheckbox v-model="transferDisableUnique" label="Disable Unique Checks (MariaDB/MySQL)" />
                  <AppCheckbox v-model="transferInsertIgnore" label="INSERT IGNORE (skip duplicate keys)" />
                </div>
              </div>
            </template>

            <!-- EXPORT OPTIONS -->
            <template v-else-if="activeTool === 'export'">
              <div class="grid grid-cols-2 gap-3">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Format</label>
                  <AppSelect v-model="exportFormat" :options="formatOptions" />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Output File / Folder Path</label>
                  <input v-model="exportOutputPath" type="text" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
                </div>
              </div>
              <div>
                <label class="block text-[11px] dbn-muted mb-1">Custom SQL Query (optional — overrides table selection)</label>
                <textarea v-model="exportSql" rows="3" placeholder="SELECT * FROM ..." class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
              </div>
              <AppCheckbox v-model="exportIncludeHeaders" label="Include CSV header row" />
            </template>

            <!-- IMPORT OPTIONS -->
            <template v-else-if="activeTool === 'import'">
              <div class="flex items-center justify-between gap-2 p-2 rounded-lg border dbn-border dbn-elevated">
                <div class="inline-flex rounded border dbn-border overflow-hidden">
                  <button
                    type="button"
                    class="px-2.5 py-1 text-xs font-medium"
                    :class="importMode === 'sql' ? 'dbn-accent-active' : 'dbn-muted dbn-hover'"
                    @click="importMode = 'sql'"
                  >
                    SQL File / Restore
                  </button>
                  <button
                    type="button"
                    class="px-2.5 py-1 text-xs font-medium border-l dbn-border"
                    :class="importMode === 'excel' ? 'dbn-accent-active' : 'dbn-muted dbn-hover'"
                    @click="importMode = 'excel'"
                  >
                    Excel / CSV Table
                  </button>
                </div>
                <button
                  v-if="importMode === 'excel'"
                  type="button"
                  class="px-2.5 py-1 rounded border dbn-border dbn-panel font-medium"
                  @click="emit('open-import-dialog')"
                >
                  Open Excel Wizard
                </button>
                <span v-else class="text-[11px] dbn-muted">Execute .sql, .sql.gz, or .zip dump directly</span>
              </div>
              <div class="grid grid-cols-2 gap-3">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Target Server</label>
                  <AppSelect v-model="tgtConnId" :options="connectionOptions" />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Target Database</label>
                  <AppSelect v-model="tgtDb" :options="tgtDbOptions" />
                </div>
              </div>
              <template v-if="importMode === 'sql'">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">SQL / Backup File Path (.sql, .sql.gz, .zip)</label>
                  <div class="flex items-center gap-1.5">
                    <input v-model="importFilePath" type="text" placeholder="D:\backups\dump.sql" class="flex-1 min-w-0 px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
                    <button
                      v-if="hasDesktopFilePicker"
                      type="button"
                      class="px-2.5 py-1.5 rounded border dbn-border dbn-elevated dbn-hover flex-shrink-0"
                      @click="browseImportFile"
                    >
                      Browse
                    </button>
                  </div>
                </div>
                <div class="flex flex-wrap items-center gap-4">
                  <AppCheckbox v-model="sqlImportDisableFk" label="Disable foreign key checks during import" />
                  <AppCheckbox v-model="sqlImportContinueOnError" label="Continue on statement error" />
                </div>
              </template>
              <template v-else>
                <div class="grid grid-cols-3 gap-3">
                  <div>
                    <label class="block text-[11px] dbn-muted mb-1">Source File Path (.xlsx / .csv)</label>
                    <div class="flex items-center gap-1.5">
                      <input v-model="importFilePath" type="text" placeholder="D:\data\file.xlsx" class="flex-1 min-w-0 px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
                      <button
                        v-if="hasDesktopFilePicker"
                        type="button"
                        class="px-2.5 py-1.5 rounded border dbn-border dbn-elevated dbn-hover flex-shrink-0"
                        @click="browseImportFile"
                      >
                        Browse
                      </button>
                    </div>
                  </div>
                  <div>
                    <label class="block text-[11px] dbn-muted mb-1">Target Table Name</label>
                    <input v-model="importTargetTable" type="text" placeholder="imported_data" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono" />
                  </div>
                  <div>
                    <label class="block text-[11px] dbn-muted mb-1">Strategy</label>
                    <AppSelect v-model="transferStrategy" :options="strategyOptions" />
                  </div>
                </div>
                <AppCheckbox v-model="importAutoIdPk" label="Auto-generate primary key (id)" />
              </template>
            </template>

            <!-- BACKUP & DUMP OPTIONS -->
            <template v-else-if="activeTool === 'backup'">
              <BackupDumpBuilder v-model="backupConfig" mode="backup" :connections="connections" />
            </template>

            <template v-else-if="activeTool === 'dump'">
              <BackupDumpBuilder v-model="dumpConfig" mode="dump" :connections="connections" />
            </template>

            <!-- Production Guard -->
            <div v-if="isTargetProd" class="p-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10">
              <AppCheckbox v-model="allowProdDestructive" label="I confirm writing to a PRODUCTION server target." />
            </div>

            <!-- Save as Task Drawer -->
            <div v-if="saveTaskOpen" class="p-3 rounded-lg border dbn-border dbn-elevated space-y-3">
              <div class="font-semibold">Save as Reusable Task</div>
              <div class="grid grid-cols-2 gap-3">
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Task Name</label>
                  <input v-model="taskName" type="text" placeholder="e.g. Daily Orders Backup" class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
                </div>
                <div>
                  <label class="block text-[11px] dbn-muted mb-1">Description</label>
                  <input v-model="taskDesc" type="text" placeholder="Optional notes..." class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
                </div>
              </div>
              <SchedulePicker v-model="taskAutoExecute" label="Auto-execute task on schedule" />
              <div class="flex justify-end gap-2">
                <button type="button" class="px-2.5 py-1 rounded border dbn-border dbn-panel" @click="saveTaskOpen = false; editingTaskId = null">Cancel</button>
                <button type="button" class="px-3 py-1 rounded dbn-btn-info font-medium" @click="saveCurrentAsTask">
                  {{ editingTaskId ? 'Update Task' : 'Save Task' }}
                </button>
              </div>
            </div>
          </div>

          <!-- Footer Action Bar -->
          <footer class="px-4 py-2.5 border-t dbn-border dbn-elevated flex items-center justify-between gap-3 flex-shrink-0">
            <div class="flex items-center gap-2">
              <span class="dbn-muted">Execution:</span>
              <div class="w-52">
                <AppSelect v-model="execMode" :options="execModeOptions" />
              </div>
            </div>
            <div class="flex items-center gap-2">
              <button
                type="button"
                class="px-3 py-1.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1.5 hover:opacity-90"
                @click="saveTaskOpen = !saveTaskOpen"
              >
                <Save class="w-3.5 h-3.5" /> Save as Task
              </button>
              <button
                type="button"
                :disabled="running"
                class="px-4 py-1.5 rounded dbn-btn-success disabled:opacity-50 font-medium inline-flex items-center gap-1.5"
                @click="runActiveTool"
              >
                <Loader2 v-if="running" class="w-3.5 h-3.5 animate-spin" />
                <Play v-else class="w-3.5 h-3.5" />
                Run Now
              </button>
            </div>
          </footer>
        </div>
      </div>

      <!-- TAB 2: SAVED TASKS -->
      <div v-else-if="mainTab === 'tasks'" class="flex-1 overflow-y-auto p-4 space-y-2">
        <div v-if="savedTasks.length === 0" class="py-12 text-center dbn-muted">
          No saved tasks yet. Configure a tool under <strong>Tools</strong> and click <strong>Save as Task</strong>.
        </div>
        <div
          v-for="task in savedTasks"
          :key="task.id"
          class="p-3 rounded-lg border dbn-border dbn-elevated flex items-center justify-between gap-3"
        >
          <div class="min-w-0 space-y-1">
            <div class="flex items-center gap-2">
              <span class="px-1.5 py-0.5 rounded border dbn-border text-[11px] uppercase font-mono">{{ task.kind }}</span>
              <span class="font-semibold truncate">{{ task.name }}</span>
              <span v-if="task.autoExecute.enabled" class="px-1.5 py-0.5 rounded bg-sky-500/20 dbn-text-info text-[11px] inline-flex items-center gap-1">
                <Clock class="w-2.5 h-2.5" />
                {{ formatScheduleBadge(task.autoExecute) }}
              </span>
              <span
                v-if="task.lastStatus"
                class="px-1.5 py-0.5 rounded text-[11px]"
                :class="task.lastStatus === 'completed' ? 'bg-emerald-500/20 dbn-text-success' : 'bg-rose-500/20 dbn-text-danger'"
              >
                {{ task.lastStatus }}
              </span>
            </div>
            <div class="text-[11px] dbn-muted truncate">
              {{ task.lastMessage || task.description || 'Ready to run' }}
            </div>
          </div>

          <div class="flex items-center gap-1.5 flex-shrink-0">
            <button type="button" class="px-2 py-1 rounded dbn-btn-success inline-flex items-center gap-1" title="Run in Background" @click="runSavedTask(task, 'background')">
              <Play class="w-3 h-3" /> Background
            </button>
            <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel hover:opacity-90" title="Run Real-time" @click="runSavedTask(task, 'realtime')">
              Real-time
            </button>
            <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel hover:opacity-90" @click="loadTaskIntoEditor(task)">
              Edit
            </button>
            <button type="button" aria-label="Duplicate task" class="w-6 h-6 flex items-center justify-center rounded border dbn-border dbn-panel hover:opacity-90" title="Duplicate" @click="duplicateSavedTask(task)">
              <Copy class="w-3 h-3" />
            </button>
            <button type="button" aria-label="Delete task" class="w-6 h-6 flex items-center justify-center rounded border dbn-border dbn-panel dbn-text-danger hover:opacity-90" title="Delete" @click="removeSavedTask(task.id)">
              <Trash2 class="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      <!-- TAB 3: TASK LISTS -->
      <div v-else class="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden">
        <!-- Existing Task Lists -->
        <div class="flex-1 overflow-y-auto p-4 space-y-2 lg:border-r dbn-border">
          <div class="flex items-center justify-between mb-2">
            <span class="font-semibold">Configured Task Lists</span>
            <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel inline-flex items-center gap-1" @click="resetListBuilder">
              <Plus class="w-3 h-3" /> New List
            </button>
          </div>
          <div v-if="taskLists.length === 0" class="py-10 text-center dbn-muted">
            No task lists yet. Build a sequence on the right.
          </div>
          <div
            v-for="tl in taskLists"
            :key="tl.id"
            class="p-3 rounded-lg border dbn-border dbn-elevated space-y-1.5"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-semibold truncate">{{ tl.name }}</span>
                <span class="text-[11px] dbn-muted">({{ tl.steps.length }} steps)</span>
                <span v-if="tl.autoExecute.enabled" class="px-1.5 py-0.5 rounded bg-sky-500/20 dbn-text-info text-[11px]">
                  Auto
                </span>
              </div>
              <div class="flex items-center gap-1">
                <button type="button" class="px-2 py-1 rounded dbn-btn-success inline-flex items-center gap-1" @click="runList(tl, 'background')">
                  <Play class="w-3 h-3" /> Run
                </button>
                <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel" @click="runList(tl, 'realtime')">
                  Real-time
                </button>
                <button type="button" class="px-2 py-1 rounded border dbn-border dbn-panel" @click="editTaskList(tl)">
                  Edit
                </button>
                <button type="button" aria-label="Delete task list" class="w-6 h-6 flex items-center justify-center rounded border dbn-border dbn-panel dbn-text-danger" @click="removeTaskList(tl.id)">
                  <Trash2 class="w-3 h-3" />
                </button>
              </div>
            </div>
            <div v-if="tl.lastMessage" class="text-[11px] dbn-muted truncate">{{ tl.lastMessage }}</div>
          </div>
        </div>

        <!-- Task List Builder -->
        <div class="w-full lg:w-[420px] border-t lg:border-t-0 dbn-border p-4 overflow-y-auto space-y-3 flex-shrink-0">
          <div class="font-semibold">{{ editingListId ? 'Edit Task List' : 'Create Task List' }}</div>
          <input v-model="listName" type="text" aria-label="Task list name" placeholder="Task list name..." class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
          <input v-model="listDesc" type="text" aria-label="Task list description" placeholder="Description..." class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input" />
          <div class="flex items-center justify-between gap-2">
            <AppCheckbox v-model="listStopOnError" label="Stop on first error" />
            <div class="w-44"><AppSelect v-model="listExecMode" :options="execModeOptions" /></div>
          </div>
          <SchedulePicker v-model="listAutoExecute" label="Auto-execute task list on schedule" />

          <!-- Add Step -->
          <div class="flex items-center gap-2 pt-1">
            <div class="flex-1"><AppSelect v-model="addStepTaskId" :options="taskSelectOptions" placeholder="Select task to add..." /></div>
            <button type="button" class="px-2.5 py-1.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1" @click="addStepToList">
              <Plus class="w-3.5 h-3.5" /> Add
            </button>
          </div>

          <!-- Ordered Steps -->
          <div class="space-y-1.5">
            <div
              v-for="(step, idx) in listSteps"
              :key="`${step.taskId}-${idx}`"
              class="p-2 rounded border dbn-border dbn-elevated flex items-center justify-between gap-2"
            >
              <div class="flex items-center gap-2 min-w-0">
                <span class="font-mono text-[11px] dbn-muted">#{{ idx + 1 }}</span>
                <AppCheckbox v-model="step.enabled" :label="taskTitle(step.taskId)" />
              </div>
              <div class="flex items-center gap-1 flex-shrink-0">
                <button type="button" aria-label="Move step up" class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:opacity-100" @click="moveStep(idx, -1)"><ArrowUp class="w-3 h-3" /></button>
                <button type="button" aria-label="Move step down" class="w-6 h-6 flex items-center justify-center rounded dbn-muted hover:opacity-100" @click="moveStep(idx, 1)"><ArrowDown class="w-3 h-3" /></button>
                <button type="button" aria-label="Remove step" class="w-6 h-6 flex items-center justify-center rounded dbn-text-danger hover:opacity-100" @click="removeStep(idx)"><Trash2 class="w-3 h-3" /></button>
              </div>
            </div>
          </div>

          <button type="button" class="w-full py-1.5 rounded dbn-btn-info font-medium" @click="saveTaskList">
            {{ editingListId ? 'Update Task List' : 'Save Task List' }}
          </button>
        </div>
      </div>
    </div>
  </AppModal>
</template>
