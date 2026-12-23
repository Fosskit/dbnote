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
  kind: "transfer" | "excel_import" | "query" | "export";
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
};
