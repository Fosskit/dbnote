export type DriverKind =
  | "sqlite"
  | "mariadb"
  | "mysql"
  | "postgres"
  | "sqlserver"
  | "clickhouse"
  | "redis";

export type EnvironmentKind = "dev" | "staging" | "prod";

export interface ConnectionGroup {
  id: string;
  name: string;
  parentId?: string | null;
  color?: string | null;
  orderIndex: number;
}

export interface SshTunnelConfig {
  enabled: boolean;
  host: string;
  port: number;
  username: string;
  authMethod: "password" | "key";
  privateKeyPath?: string | null;
  password?: string | null;
  passphrase?: string | null;
  hasPassword?: boolean;
  hasPassphrase?: boolean;
}

export interface ConnectionTestResult {
  ok: boolean;
  latencyMs: number;
  message: string;
}

export interface ConnectionConfig {
  id: string;
  name: string;
  driver: DriverKind;
  groupId?: string | null;
  environment: EnvironmentKind;
  readOnly: boolean;
  databasePath?: string | null;
  host?: string | null;
  port?: number | null;
  database?: string | null;
  visibleDatabases?: string[] | null;
  username?: string | null;
  password?: string | null;
  hasPassword?: boolean;
  ssl?: boolean;
  sslVerify?: boolean;
  ssh?: SshTunnelConfig | null;
}

export interface DriverStatus {
  id: DriverKind;
  name: string;
  packageName: string;
  installed: boolean;
  builtIn: boolean;
  version?: string | null;
  downloadUrl?: string | null;
}

export interface DriverManifest {
  manifestUrl?: string | null;
  drivers: Array<{
    id: DriverKind;
    name: string;
    packageName: string;
    moduleName: string;
    version: string;
    downloadUrl?: string | null;
    sha256?: string | null;
    builtIn: boolean;
  }>;
}

export interface QueryResult {
  columns: string[];
  rows: unknown[][];
  rowCount: number;
  executionTimeMs: number;
  riskLevel: "read" | "write" | "destructive";
  message?: string | null;
}

export interface TableColumnInfo {
  name: string;
  dataType: string;
  nullable: boolean;
  primaryKey: boolean;
  defaultValue?: string | null;
  autoIncrement?: boolean;
  extra?: string;
  comment?: string | null;
}

export interface TableIndexInfo {
  name: string;
  columns: string[];
  unique: boolean;
  primary: boolean;
  indexType?: string | null;
}

export interface TableForeignKeyInfo {
  name: string;
  column: string;
  referencedTable: string;
  referencedColumn: string;
  onUpdate?: string | null;
  onDelete?: string | null;
}

export interface TableTriggerInfo {
  name: string;
  timing: string;
  event: string;
  statement: string;
}

export interface TableDetails {
  tableName: string;
  database?: string | null;
  ddl: string;
  columns: TableColumnInfo[];
  indexes: TableIndexInfo[];
  foreignKeys: TableForeignKeyInfo[];
  triggers: TableTriggerInfo[];
}

export interface TableAlterRequest {
  action:
    | "add_column"
    | "drop_column"
    | "modify_column"
    | "add_index"
    | "drop_index"
    | "add_fk"
    | "drop_fk"
    | "drop_trigger";
  database?: string | null;
  columnName?: string | null;
  newColumnName?: string | null;
  dataType?: string | null;
  nullable?: boolean;
  defaultValue?: string | null;
  indexName?: string | null;
  indexColumns?: string[];
  unique?: boolean;
  allowDestructive?: boolean;
  fkName?: string | null;
  fkColumn?: string | null;
  refTable?: string | null;
  refColumn?: string | null;
  onDelete?: string | null;
  triggerName?: string | null;
}

export interface TableRowsPage {
  tableName: string;
  columns: string[];
  rows: unknown[][];
  totalRows: number;
  offset: number;
  limit: number;
}

export interface TableRowUpdate {
  where: Record<string, unknown>;
  values: Record<string, unknown>;
}

export interface TableMutationRequest {
  database?: string | null;
  inserts: Array<Record<string, unknown>>;
  updates: TableRowUpdate[];
  deletes: Array<Record<string, unknown>>;
  allowDestructive?: boolean;
}

export interface TableMutationResult {
  inserted: number;
  updated: number;
  deleted: number;
}

export interface TransactionStatus {
  connectionId: string;
  mode: "auto" | "manual";
  inTransaction: boolean;
  pendingStatements: number;
}

export interface SqlFileNode {
  name: string;
  path: string;
  isDir: boolean;
  isRoot?: boolean;
  rootId?: string;
  children: SqlFileNode[];
}

export interface AttachedFolder {
  id: string;
  name: string;
  path: string;
}

export interface SavedQuery {
  id: string;
  title: string;
  sql: string;
  connectionId?: string | null;
  database?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface SqlDiagnostic {
  line: number;
  column: number;
  endLine: number;
  endColumn: number;
  message: string;
  severity: "error" | "warning" | "info";
}

export interface ConnectionSchemaCache {
  connectionId: string;
  databases: string[];
  tablesByDatabase: Record<string, string[]>;
  columnsByTable: Record<string, TableColumnInfo[]>;
}

export interface NotebookMeta {
  id: string;
  name: string;
  description: string;
  diaryMode?: boolean;
  defaultConnectionId?: string | null;
  orderIndex: number;
  createdAt: string;
  updatedAt: string;
}

export interface NotebookPageMeta {
  id: string;
  notebookId: string;
  title: string;
  orderIndex: number;
  createdAt: string;
  updatedAt: string;
}

export interface NotebookLibrary {
  notebooks: NotebookMeta[];
  pages: NotebookPageMeta[];
}

export interface NotebookSnapshotMeta {
  id: string;
  blockId: string;
  pageId: string;
  createdAt: string;
  columns: string[];
  totalRows: number;
  executionTimeMs?: number | null;
}

export interface NotebookBlock {
  id: string;
  kind: "sql" | "note";
  title: string;
  sql: string;
  notes: string;
  connectionId?: string | null;
  database?: string | null;
  snapshot?: NotebookSnapshotMeta | null;
  orderIndex: number;
  createdAt: string;
  updatedAt: string;
}

export interface NotebookPage {
  id: string;
  notebookId: string;
  title: string;
  orderIndex: number;
  blocks: NotebookBlock[];
  createdAt: string;
  updatedAt: string;
}

export interface NotebookSnapshot {
  id: string;
  blockId: string;
  pageId: string;
  createdAt: string;
  columns: string[];
  rows: unknown[][];
  totalRows: number;
  executionTimeMs?: number | null;
  sql: string;
  connectionId?: string | null;
  database?: string | null;
}

export interface NotebookSnapshotPage {
  id: string;
  blockId: string;
  pageId: string;
  createdAt: string;
  columns: string[];
  rows: unknown[][];
  totalRows: number;
  offset: number;
  limit: number;
  executionTimeMs?: number | null;
}

export interface ExcelColumnSuggestion {
  sourceIndex: number;
  sourceName: string;
  targetName: string;
  inferredType: string;
  nullable: boolean;
  sampleValues: string[];
}

export interface ExcelPreviewResponse {
  sheets: string[];
  activeSheet: string;
  totalRows: number;
  columns: ExcelColumnSuggestion[];
  previewRows: unknown[][];
}

export interface ExcelNewColumnSpec {
  sourceIndex: number;
  sourceName: string;
  targetName: string;
  dataType: string;
  nullable: boolean;
  primaryKey: boolean;
  indexed: boolean;
  include: boolean;
  autoIncrement?: boolean;
  defaultValue?: string | null;
  extra?: string;
  comment?: string | null;
}

export interface ExcelColumnMapping {
  sourceIndex: number;
  sourceName: string;
  targetColumn: string;
}

export interface ExcelImportRequest {
  connectionId: string;
  database?: string | null;
  mode: "create" | "existing";
  tableName: string;
  filename: string;
  contentBase64: string;
  sheetName: string;
  hasHeader: boolean;
  batchSize?: number;
  autoIdPk?: boolean;
  allowDestructive?: boolean;
  newColumns?: ExcelNewColumnSpec[];
  mappings?: ExcelColumnMapping[];
}

export interface ExcelImportResult {
  tableName: string;
  createdTable: boolean;
  insertedRows: number;
  ddl?: string | null;
}

export interface ContentSearchMatch {
  source: "file" | "query";
  idOrPath: string;
  title: string;
  line: number;
  snippet: string;
  connectionId?: string | null;
}

export interface ActiveSessionEntry {
  sessionId: string;
  connectionId: string;
  connectionName: string;
  driver: DriverKind;
  host?: string | null;
  database?: string | null;
  kind: "operation" | "transaction";
  status: "running" | "in_transaction";
  startedAt: string;
  durationMs: number;
  pendingStatements: number;
  queryId?: string | null;
}

export interface ConnectionPoolSummary {
  connectionId: string;
  connectionName: string;
  driver: DriverKind;
  activeCount: number;
  maxConcurrent: number;
  inTransaction: boolean;
}

export interface ActiveConnectionsSnapshot {
  maxConcurrentPerConnection: number;
  sessions: ActiveSessionEntry[];
  connections: ConnectionPoolSummary[];
}

export interface SnapshotSummary {
  id: string;
  blockId: string;
  pageId: string;
  notebookName: string;
  pageTitle: string;
  blockTitle: string;
  createdAt: string;
  columns: string[];
  totalRows: number;
  executionTimeMs?: number | null;
  sql: string;
  connectionId?: string | null;
  database?: string | null;
}

export type TransferStrategy = "create" | "drop_create" | "append" | "truncate_insert" | "replace";

export interface RowsTransferRequest {
  targetConnectionId: string;
  targetDatabase?: string | null;
  targetTable: string;
  strategy: TransferStrategy;
  autoIdPk?: boolean;
  batchSize?: number;
  columns: string[];
  rows: unknown[][];
  allowDestructive?: boolean;
  newColumns?: ExcelNewColumnSpec[];
  mappings?: ExcelColumnMapping[];
}

export interface TableTransferRequest {
  sourceConnectionId: string;
  sourceDatabase?: string | null;
  sourceTable: string;
  targetConnectionId: string;
  targetDatabase?: string | null;
  targetTable: string;
  strategy: TransferStrategy;
  autoIdPk?: boolean;
  batchSize?: number;
  cloneSourceDdl?: boolean;
  disableForeignKeys?: boolean;
  disableUniqueChecks?: boolean;
  insertIgnore?: boolean;
  mode?: ExecutionMode;
  allowDestructive?: boolean;
  newColumns?: ExcelNewColumnSpec[];
  mappings?: ExcelColumnMapping[];
}

export interface TransferResult {
  jobId: string;
  tableName: string;
  strategy: TransferStrategy;
  insertedRows: number;
  ddl?: string | null;
}

export interface BackgroundJob {
  id: string;
  kind: "transfer" | "excel_import" | "sql_import" | "query" | "export" | "backup" | "dump" | "task_list";
  title: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  progress: number;
  processedRows: number;
  totalRows: number;
  detail: string;
  startedAt: string;
  finishedAt?: string | null;
  durationMs: number;
  queryId?: string | null;
  taskKind?: TaskKind | null;
  taskConfig?: Record<string, unknown> | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    let message = text || res.statusText || "Request failed";
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed.detail) message = parsed.detail;
    } catch {
      // Response is plain text, keep as-is.
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}

export const api = {
  listConnections: () =>
    request<{ groups: ConnectionGroup[]; connections: ConnectionConfig[] }>("/connections"),
  saveGroup: (group: ConnectionGroup) =>
    request<ConnectionGroup>("/groups", { method: "POST", body: JSON.stringify(group) }),
  deleteGroup: (id: string) =>
    request<{ ok: boolean }>(`/groups/${encodeURIComponent(id)}`, { method: "DELETE" }),
  saveConnection: (conn: ConnectionConfig) =>
    request<ConnectionConfig>("/connections", { method: "POST", body: JSON.stringify(conn) }),
  testConnection: (conn: ConnectionConfig) =>
    request<ConnectionTestResult>("/connections/test", { method: "POST", body: JSON.stringify(conn) }),
  deleteConnection: (id: string) =>
    request<{ ok: boolean }>(`/connections/${encodeURIComponent(id)}`, { method: "DELETE" }),

  listDatabases: (connectionId: string) =>
    request<string[]>(`/connections/${encodeURIComponent(connectionId)}/databases`),
  listTables: (connectionId: string, database?: string) => {
    const qs = database ? `?database=${encodeURIComponent(database)}` : "";
    return request<string[]>(`/connections/${encodeURIComponent(connectionId)}/tables${qs}`);
  },
  listColumns: (connectionId: string, tableName: string, database?: string) => {
    const qs = database ? `?database=${encodeURIComponent(database)}` : "";
    return request<TableColumnInfo[]>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/columns${qs}`,
    );
  },
  getTableDetails: (connectionId: string, tableName: string, database?: string) => {
    const qs = database ? `?database=${encodeURIComponent(database)}` : "";
    return request<TableDetails>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/details${qs}`,
    );
  },
  alterTable: (connectionId: string, tableName: string, req: TableAlterRequest) =>
    request<{ ok: boolean; sql: string }>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/alter`,
      { method: "POST", body: JSON.stringify(req) },
    ),
  getDdl: (connectionId: string, tableName: string, database?: string) => {
    const qs = database ? `?database=${encodeURIComponent(database)}` : "";
    return request<{ ddl: string }>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/ddl${qs}`,
    );
  },
  fetchTableRows: (
    connectionId: string,
    tableName: string,
    offset = 0,
    limit = 50,
    database?: string,
    whereClause?: string,
    orderBy?: string,
  ) => {
    const params = new URLSearchParams({ offset: String(offset), limit: String(limit) });
    if (database) params.set("database", database);
    if (whereClause?.trim()) params.set("where_clause", whereClause.trim());
    if (orderBy?.trim()) params.set("order_by", orderBy.trim());
    return request<TableRowsPage>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/rows?${params.toString()}`,
    );
  },
  mutateTable: (connectionId: string, tableName: string, req: TableMutationRequest) =>
    request<TableMutationResult>(
      `/connections/${encodeURIComponent(connectionId)}/tables/${encodeURIComponent(tableName)}/mutate`,
      { method: "POST", body: JSON.stringify(req) },
    ),

  executeQuery: (
    connectionId: string,
    sql: string,
    allowDestructive = false,
    database?: string,
    options?: { queryId?: string; signal?: AbortSignal },
  ) =>
    request<QueryResult>("/query", {
      method: "POST",
      signal: options?.signal,
      body: JSON.stringify({
        connectionId,
        sql,
        allowDestructive,
        database: database || null,
        queryId: options?.queryId,
      }),
    }),
  cancelQuery: (queryId: string) =>
    request<{ cancelled: boolean }>("/query/cancel", {
      method: "POST",
      body: JSON.stringify({ queryId }),
    }),

  getTxStatus: (connectionId: string) =>
    request<TransactionStatus>(`/transactions/${encodeURIComponent(connectionId)}`),
  beginTx: (connectionId: string) =>
    request<TransactionStatus>(`/transactions/${encodeURIComponent(connectionId)}/begin`, { method: "POST" }),
  commitTx: (connectionId: string) =>
    request<TransactionStatus>(`/transactions/${encodeURIComponent(connectionId)}/commit`, { method: "POST" }),
  rollbackTx: (connectionId: string) =>
    request<TransactionStatus>(`/transactions/${encodeURIComponent(connectionId)}/rollback`, { method: "POST" }),

  listSqlFiles: () => request<SqlFileNode[]>("/sql-files"),
  attachSqlFolder: (path: string, name?: string) =>
    request<AttachedFolder>("/sql-files/attach", { method: "POST", body: JSON.stringify({ path, name }) }),
  detachSqlRoot: (rootId: string) =>
    request<{ ok: boolean }>(`/sql-files/attach?root_id=${encodeURIComponent(rootId)}`, { method: "DELETE" }),
  readSqlFile: (path: string) =>
    request<{ path: string; content: string }>(`/sql-files/content?path=${encodeURIComponent(path)}`),
  saveSqlFile: (path: string, content: string) =>
    request<{ path: string }>("/sql-files/save", { method: "POST", body: JSON.stringify({ path, content }) }),
  createSqlFolder: (path: string) =>
    request<{ path: string }>("/sql-files/folder", { method: "POST", body: JSON.stringify({ path, content: "" }) }),
  deleteSqlPath: (path: string) =>
    request<{ ok: boolean }>(`/sql-files?path=${encodeURIComponent(path)}`, { method: "DELETE" }),

  listQueries: () => request<SavedQuery[]>("/queries"),
  saveQuery: (query: SavedQuery) =>
    request<SavedQuery>("/queries", { method: "POST", body: JSON.stringify(query) }),
  deleteQuery: (id: string) =>
    request<{ ok: boolean }>(`/queries/${encodeURIComponent(id)}`, { method: "DELETE" }),

  lintSql: (sql: string, driver: DriverKind = "sqlite") =>
    request<SqlDiagnostic[]>("/sql/lint", { method: "POST", body: JSON.stringify({ sql, driver }) }),
  formatSql: (sql: string, driver: DriverKind = "sqlite") =>
    request<{ formatted: string }>("/sql/format", { method: "POST", body: JSON.stringify({ sql, driver }) }),
  getSchemaCache: (connectionId: string, database?: string, refresh = false) => {
    const params = new URLSearchParams();
    if (database) params.set("database", database);
    if (refresh) params.set("refresh", "true");
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<ConnectionSchemaCache>(`/connections/${encodeURIComponent(connectionId)}/schema-cache${qs}`);
  },

  loadNotebookLibrary: () => request<NotebookLibrary>("/notebook/library"),
  saveNotebook: (notebook: NotebookMeta) =>
    request<NotebookMeta>("/notebook/notebooks", { method: "POST", body: JSON.stringify(notebook) }),
  deleteNotebook: (id: string) =>
    request<{ ok: boolean }>(`/notebook/notebooks/${encodeURIComponent(id)}`, { method: "DELETE" }),
  loadNotebookPage: (id: string) => request<NotebookPage | null>(`/notebook/pages/${encodeURIComponent(id)}`),
  saveNotebookPage: (page: NotebookPage) =>
    request<NotebookPage>("/notebook/pages", { method: "POST", body: JSON.stringify(page) }),
  deleteNotebookPage: (id: string) =>
    request<{ ok: boolean }>(`/notebook/pages/${encodeURIComponent(id)}`, { method: "DELETE" }),
  saveSnapshot: (snapshot: NotebookSnapshot) =>
    request<NotebookSnapshotMeta>("/notebook/snapshots", { method: "POST", body: JSON.stringify(snapshot) }),
  listSnapshots: () => request<SnapshotSummary[]>("/notebook/snapshots"),
  loadSnapshotPage: (id: string, offset = 0, limit = 25) =>
    request<NotebookSnapshotPage | null>(
      `/notebook/snapshots/${encodeURIComponent(id)}/page?offset=${offset}&limit=${limit}`,
    ),
  loadSnapshotRaw: (id: string) =>
    request<NotebookSnapshot | null>(`/notebook/snapshots/${encodeURIComponent(id)}`),
  deleteSnapshot: (id: string) =>
    request<{ ok: boolean }>(`/notebook/snapshots/${encodeURIComponent(id)}`, { method: "DELETE" }),

  listDrivers: () => request<DriverStatus[]>("/drivers"),
  getDriverManifest: () => request<DriverManifest>("/drivers/manifest"),
  refreshDriverManifest: (manifestUrl: string) =>
    request<DriverManifest>("/drivers/manifest/refresh", {
      method: "POST",
      body: JSON.stringify({ manifest_url: manifestUrl }),
    }),
  installDriver: (driverId: DriverKind) =>
    request<DriverStatus>(`/drivers/${encodeURIComponent(driverId)}/install`, { method: "POST" }),
  previewExcelImport: (payload: {
    filename: string;
    contentBase64: string;
    sheetName?: string;
    hasHeader?: boolean;
    driver?: DriverKind;
  }) => request<ExcelPreviewResponse>("/import/excel/preview", { method: "POST", body: JSON.stringify(payload) }),
  executeExcelImport: (payload: ExcelImportRequest) =>
    request<ExcelImportResult>("/import/excel/execute", { method: "POST", body: JSON.stringify(payload) }),
  searchContent: (q: string) =>
    request<ContentSearchMatch[]>(`/search/content?q=${encodeURIComponent(q)}`),
  getActiveConnections: () => request<ActiveConnectionsSnapshot>("/connections/active"),
  disconnectConnection: (connectionId: string) =>
    request<{ cancelledQueries: number; closedTransaction: boolean }>(
      `/connections/${encodeURIComponent(connectionId)}/disconnect`,
      { method: "POST" },
    ),
  inferTransferColumns: (payload: { columns: string[]; rows: unknown[][]; driver?: DriverKind }) =>
    request<ExcelColumnSuggestion[]>("/transfer/infer-columns", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  transferRows: (payload: RowsTransferRequest) =>
    request<TransferResult>("/transfer/rows", { method: "POST", body: JSON.stringify(payload) }),
  transferTable: (payload: TableTransferRequest) =>
    request<TransferResult>("/transfer/table", { method: "POST", body: JSON.stringify(payload) }),
  listJobs: () => request<BackgroundJob[]>("/jobs"),
  cancelJob: (jobId: string) => request<{ ok: boolean }>(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: "POST" }),
  clearFinishedJobs: () => request<{ removed: number }>("/jobs/finished", { method: "DELETE" }),

  runMultiTransfer: (payload: MultiTransferRequest) =>
    request<ToolRunResult>("/tools/transfer", { method: "POST", body: JSON.stringify(payload) }),
  runExportTool: (payload: ExportToolRequest) =>
    request<ToolRunResult>("/tools/export", { method: "POST", body: JSON.stringify(payload) }),
  runBackupTool: (payload: BackupToolRequest) =>
    request<ToolRunResult>("/tools/backup", { method: "POST", body: JSON.stringify(payload) }),
  runDumpTool: (payload: DumpToolRequest) =>
    request<ToolRunResult>("/tools/dump", { method: "POST", body: JSON.stringify(payload) }),
  runSqlImport: (payload: SqlImportRequest) =>
    request<ToolRunResult>("/tools/sql-import", { method: "POST", body: JSON.stringify(payload) }),

  listTasks: () => request<SavedTask[]>("/tasks"),
  createTask: (payload: SavedTaskCreate) =>
    request<SavedTask>("/tasks", { method: "POST", body: JSON.stringify(payload) }),
  updateTask: (taskId: string, payload: Partial<SavedTaskCreate>) =>
    request<SavedTask>(`/tasks/${encodeURIComponent(taskId)}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteTask: (taskId: string) =>
    request<{ ok: boolean }>(`/tasks/${encodeURIComponent(taskId)}`, { method: "DELETE" }),
  runTask: (taskId: string, payload?: { mode?: ExecutionMode; allowDestructive?: boolean }) =>
    request<ToolRunResult>(`/tasks/${encodeURIComponent(taskId)}/run`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),

  listTaskLists: () => request<TaskList[]>("/task-lists"),
  createTaskList: (payload: TaskListCreate) =>
    request<TaskList>("/task-lists", { method: "POST", body: JSON.stringify(payload) }),
  updateTaskList: (listId: string, payload: Partial<TaskListCreate>) =>
    request<TaskList>(`/task-lists/${encodeURIComponent(listId)}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteTaskList: (listId: string) =>
    request<{ ok: boolean }>(`/task-lists/${encodeURIComponent(listId)}`, { method: "DELETE" }),
  runTaskList: (listId: string, payload?: { mode?: ExecutionMode; allowDestructive?: boolean }) =>
    request<ToolRunResult>(`/task-lists/${encodeURIComponent(listId)}/run`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),

  getWorkspace: () => request<WorkspaceState>("/workspace"),
  saveWorkspace: (patch: Partial<WorkspaceState>) =>
    request<WorkspaceState>("/workspace", { method: "PUT", body: JSON.stringify(patch) }),

  getSystemVersion: () => request<SystemVersionInfo>("/system/version"),
  checkForUpdate: (channel: "beta" | "stable" = "beta") =>
    request<UpdateCheckResult>(`/system/check-update?channel=${encodeURIComponent(channel)}`),
  downloadUpdate: (payload: { downloadUrl: string; assetName: string; sha256?: string | null }) =>
    request<{ installerPath: string }>("/system/download-update", { method: "POST", body: JSON.stringify(payload) }),
  applyUpdate: (installerPath: string) =>
    request<{ ok: boolean; action: string; message: string }>("/system/apply-update", {
      method: "POST",
      body: JSON.stringify({ installerPath }),
    }),
};

export interface SystemVersionInfo {
  appName: string;
  version: string;
  platform: string;
  frozen: boolean;
  dataDir: string;
  githubRepo: string;
}

export interface UpdateCheckResult {
  currentVersion: string;
  channel: "beta" | "stable";
  updateAvailable: boolean;
  latestVersion: string;
  releaseNotes: string;
  publishedAt?: string | null;
  downloadUrl: string | null;
  assetName: string | null;
  sha256: string | null;
  htmlUrl: string;
}

export interface WorkspaceState {
  tabs: Array<Record<string, unknown>>;
  activeTabId: string | null;
  activeConnectionId: string | null;
  layoutPanels: Array<Record<string, unknown>>;
  layoutSizes: Record<string, number>;
  explorerExpandedConns: string[];
  explorerExpandedDbs: string[];
  theme: Record<string, unknown>;
}

export type TaskKind = "transfer" | "export" | "import" | "backup" | "dump";
export type ExecutionMode = "realtime" | "background";

export type ScheduleType = "manual" | "interval" | "startup" | "daily" | "weekly" | "monthly" | "cron";

export interface AutoExecuteConfig {
  enabled: boolean;
  scheduleType: ScheduleType;
  intervalMinutes: number;
  hour?: number;
  minute?: number;
  daysOfWeek?: number[];
  daysOfMonth?: number[];
  cronExpression?: string;
}

export interface SavedTask {
  id: string;
  name: string;
  kind: TaskKind;
  description: string;
  config: Record<string, unknown>;
  executionMode: ExecutionMode;
  autoExecute: AutoExecuteConfig;
  createdAt: string;
  updatedAt: string;
  lastRunAt?: string | null;
  lastStatus?: string | null;
  lastMessage?: string | null;
}

export interface SavedTaskCreate {
  name: string;
  kind: TaskKind;
  description?: string;
  config: Record<string, unknown>;
  executionMode?: ExecutionMode;
  autoExecute?: AutoExecuteConfig;
}

export interface TaskListStep {
  taskId: string;
  enabled: boolean;
  order: number;
}

export interface TaskList {
  id: string;
  name: string;
  description: string;
  stopOnError: boolean;
  executionMode: ExecutionMode;
  autoExecute: AutoExecuteConfig;
  steps: TaskListStep[];
  createdAt: string;
  updatedAt: string;
  lastRunAt?: string | null;
  lastStatus?: string | null;
  lastMessage?: string | null;
}

export interface TaskListCreate {
  name: string;
  description?: string;
  stopOnError?: boolean;
  executionMode?: ExecutionMode;
  autoExecute?: AutoExecuteConfig;
  steps: TaskListStep[];
}

export interface ToolRunResult {
  jobId: string;
  status: string;
  message: string;
  outputPath?: string | null;
  rowsProcessed: number;
  details: string[];
}

export interface MultiTransferRequest {
  sourceConnectionId: string;
  sourceDatabase?: string;
  tables: string[];
  targetConnectionId: string;
  targetDatabase?: string;
  strategy: TransferStrategy;
  tablePrefix?: string;
  batchSize?: number;
  disableForeignKeys?: boolean;
  disableUniqueChecks?: boolean;
  insertIgnore?: boolean;
  allowDestructive?: boolean;
  mode?: ExecutionMode;
}

export interface ExportToolRequest {
  connectionId: string;
  database?: string;
  tables: string[];
  sql?: string;
  format: "csv" | "json" | "xlsx" | "sql";
  outputPath: string;
  includeHeaders?: boolean;
  mode?: ExecutionMode;
}

export interface BackupDatabaseTarget {
  database?: string | null;
  allTables: boolean;
  tables: string[];
}

export interface BackupToolRequest {
  connectionId: string;
  database?: string;
  tables: string[];
  databases?: BackupDatabaseTarget[];
  outputPath: string;
  outputMode?: "single_file" | "per_database";
  compression?: "none" | "zip" | "gzip";
  addTimestamp?: boolean;
  includeCreateDatabase?: boolean;
  includeSchema?: boolean;
  includeData?: boolean;
  dropBeforeCreate?: boolean;
  ifNotExists?: boolean;
  includeIndexes?: boolean;
  includeTriggers?: boolean;
  includeViews?: boolean;
  includeRoutines?: boolean;
  includeEvents?: boolean;
  disableForeignKeys?: boolean;
  singleTransaction?: boolean;
  lockTables?: boolean;
  insertMode?: "extended" | "single" | "insert_ignore" | "replace";
  insertBatchSize?: number;
  completeInserts?: boolean;
  hexBlob?: boolean;
  compressZip?: boolean;
  mode?: ExecutionMode;
}

export interface DumpToolRequest {
  connectionId: string;
  database?: string;
  tables: string[];
  databases?: BackupDatabaseTarget[];
  outputPath: string;
  outputMode?: "single_file" | "per_database";
  compression?: "none" | "zip" | "gzip";
  addTimestamp?: boolean;
  includeCreateDatabase?: boolean;
  dropTable?: boolean;
  createTable?: boolean;
  ifNotExists?: boolean;
  includeData?: boolean;
  includeTriggers?: boolean;
  includeViews?: boolean;
  includeRoutines?: boolean;
  includeEvents?: boolean;
  insertBatchSize?: number;
  insertMode?: "extended" | "single" | "insert_ignore" | "replace";
  completeInserts?: boolean;
  hexBlob?: boolean;
  disableForeignKeys?: boolean;
  singleTransaction?: boolean;
  lockTables?: boolean;
  mode?: ExecutionMode;
}

export interface SqlImportRequest {
  connectionId: string;
  database?: string;
  filePath: string;
  continueOnError?: boolean;
  disableForeignKeys?: boolean;
  allowDestructive?: boolean;
  mode?: ExecutionMode;
}
