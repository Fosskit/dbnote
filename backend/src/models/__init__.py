from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


EnvironmentKind = Literal["dev", "staging", "prod"]
DriverKind = Literal["sqlite", "mariadb", "mysql", "postgres", "sqlserver", "clickhouse", "redis"]
SqlRiskLevel = Literal["read", "write", "destructive"]


class ConnectionGroup(CamelModel):
    id: str
    name: str
    parent_id: str | None = None
    color: str | None = None
    order_index: int = 0


class SshTunnelConfig(CamelModel):
    enabled: bool = False
    host: str = ""
    port: int = 22
    username: str = ""
    auth_method: Literal["password", "key"] = "password"
    private_key_path: str | None = None
    password: str | None = None
    passphrase: str | None = None
    has_password: bool = False
    has_passphrase: bool = False


class ConnectionConfig(CamelModel):
    id: str
    name: str
    driver: DriverKind = "sqlite"
    group_id: str | None = None
    environment: EnvironmentKind = "dev"
    read_only: bool = False
    database_path: str | None = None
    host: str | None = None
    port: int | None = None
    database: str | None = None
    visible_databases: list[str] | None = None
    username: str | None = None
    # Write-only on save; never returned in API responses (stored encrypted in SecretVault).
    password: str | None = None
    has_password: bool = False
    ssl: bool = False
    ssl_verify: bool = True
    ssh: SshTunnelConfig | None = None


class ConnectionTestResult(CamelModel):
    ok: bool
    latency_ms: int
    message: str


class DriverDescriptor(CamelModel):
    id: DriverKind
    name: str
    package_name: str
    module_name: str
    version: str = "latest"
    download_url: str | None = None
    sha256: str | None = None
    built_in: bool = False


class DriverStatus(CamelModel):
    id: DriverKind
    name: str
    package_name: str
    installed: bool
    built_in: bool = False
    version: str | None = None
    download_url: str | None = None


class DriverManifest(CamelModel):
    manifest_url: str | None = None
    drivers: list[DriverDescriptor] = []


class QueryRequest(CamelModel):
    connection_id: str
    sql: str
    database: str | None = None
    allow_destructive: bool = False
    query_id: str | None = None


class CancelQueryRequest(CamelModel):
    query_id: str


class QueryResult(CamelModel):
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    execution_time_ms: int
    risk_level: SqlRiskLevel = "read"
    message: str | None = None


class TableColumnInfo(CamelModel):
    name: str
    data_type: str
    nullable: bool = True
    primary_key: bool = False
    default_value: str | None = None
    auto_increment: bool = False
    extra: str = ""
    comment: str | None = None


class TableIndexInfo(CamelModel):
    name: str
    columns: list[str]
    unique: bool = False
    primary: bool = False
    index_type: str | None = None


class TableForeignKeyInfo(CamelModel):
    name: str
    column: str
    referenced_table: str
    referenced_column: str
    on_update: str | None = None
    on_delete: str | None = None


class TableTriggerInfo(CamelModel):
    name: str
    timing: str
    event: str
    statement: str = ""


class TableDetails(CamelModel):
    table_name: str
    database: str | None = None
    ddl: str = ""
    columns: list[TableColumnInfo] = []
    indexes: list[TableIndexInfo] = []
    foreign_keys: list[TableForeignKeyInfo] = []
    triggers: list[TableTriggerInfo] = []


class TableAlterRequest(CamelModel):
    action: Literal[
        "add_column",
        "drop_column",
        "modify_column",
        "add_index",
        "drop_index",
        "add_fk",
        "drop_fk",
        "drop_trigger",
    ]
    database: str | None = None
    column_name: str | None = None
    new_column_name: str | None = None
    data_type: str | None = None
    nullable: bool = True
    default_value: str | None = None
    index_name: str | None = None
    index_columns: list[str] = []
    unique: bool = False
    fk_name: str | None = None
    fk_column: str | None = None
    ref_table: str | None = None
    ref_column: str | None = None
    on_delete: str | None = None
    trigger_name: str | None = None
    allow_destructive: bool = False


class TableRowsPage(CamelModel):
    table_name: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    offset: int
    limit: int


class TableRowUpdate(CamelModel):
    where: dict[str, Any]
    values: dict[str, Any]


class TableMutationRequest(CamelModel):
    database: str | None = None
    inserts: list[dict[str, Any]] = []
    updates: list[TableRowUpdate] = []
    deletes: list[dict[str, Any]] = []
    allow_destructive: bool = False


class TableMutationResult(CamelModel):
    inserted: int
    updated: int
    deleted: int


class SqlFileNode(CamelModel):
    name: str
    path: str
    is_dir: bool
    is_root: bool = False
    root_id: str = "default"
    children: list["SqlFileNode"] = []


class AttachedFolder(CamelModel):
    id: str
    name: str
    path: str


class TransactionStatus(CamelModel):
    connection_id: str
    mode: Literal["auto", "manual"]
    in_transaction: bool
    pending_statements: int = 0


class SavedQuery(CamelModel):
    id: str
    title: str
    sql: str = ""
    connection_id: str | None = None
    database: str | None = None
    created_at: str
    updated_at: str


class SqlDiagnostic(CamelModel):
    line: int
    column: int
    end_line: int
    end_column: int
    message: str
    severity: Literal["error", "warning", "info"] = "error"


class SqlTextRequest(CamelModel):
    sql: str
    driver: DriverKind = "sqlite"


class ConnectionSchemaCache(CamelModel):
    connection_id: str
    databases: list[str] = []
    tables_by_database: dict[str, list[str]] = {}
    columns_by_table: dict[str, list[TableColumnInfo]] = {}


class NotebookMeta(CamelModel):
    id: str
    name: str
    description: str = ""
    diary_mode: bool = False
    default_connection_id: str | None = None
    order_index: int = 0
    created_at: str
    updated_at: str


class NotebookPageMeta(CamelModel):
    id: str
    notebook_id: str
    title: str
    order_index: int = 0
    created_at: str
    updated_at: str


class NotebookLibrary(CamelModel):
    notebooks: list[NotebookMeta] = []
    pages: list[NotebookPageMeta] = []


class NotebookSnapshotMeta(CamelModel):
    id: str
    block_id: str
    page_id: str
    created_at: str
    columns: list[str]
    total_rows: int
    execution_time_ms: int | None = None


class NotebookBlock(CamelModel):
    id: str
    kind: Literal["sql", "note"] = "sql"
    title: str = ""
    sql: str = ""
    notes: str = ""
    connection_id: str | None = None
    database: str | None = None
    snapshot: NotebookSnapshotMeta | None = None
    order_index: int = 0
    created_at: str
    updated_at: str


class NotebookPage(CamelModel):
    id: str
    notebook_id: str
    title: str
    order_index: int = 0
    blocks: list[NotebookBlock] = []
    created_at: str
    updated_at: str


class NotebookSnapshot(CamelModel):
    id: str
    block_id: str
    page_id: str
    created_at: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    execution_time_ms: int | None = None
    sql: str = ""
    connection_id: str | None = None
    database: str | None = None


class NotebookSnapshotPage(CamelModel):
    id: str
    block_id: str
    page_id: str
    created_at: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    offset: int
    limit: int
    execution_time_ms: int | None = None


class ExcelColumnSuggestion(CamelModel):
    source_index: int
    source_name: str
    target_name: str
    inferred_type: str
    nullable: bool = True
    sample_values: list[str] = []


class ExcelPreviewRequest(CamelModel):
    filename: str
    content_base64: str
    sheet_name: str | None = None
    has_header: bool = True
    driver: DriverKind = "mariadb"


class ExcelPreviewResponse(CamelModel):
    sheets: list[str]
    active_sheet: str
    total_rows: int
    columns: list[ExcelColumnSuggestion]
    preview_rows: list[list[Any]]


class ExcelNewColumnSpec(CamelModel):
    source_index: int
    source_name: str
    target_name: str
    data_type: str
    nullable: bool = True
    primary_key: bool = False
    indexed: bool = False
    include: bool = True
    auto_increment: bool = False
    default_value: str | None = None
    extra: str = ""
    comment: str | None = None


class ExcelColumnMapping(CamelModel):
    source_index: int
    source_name: str
    target_column: str


class ExcelImportRequest(CamelModel):
    connection_id: str
    database: str | None = None
    mode: Literal["create", "existing"]
    table_name: str
    filename: str
    content_base64: str
    sheet_name: str
    has_header: bool = True
    batch_size: int = 500
    auto_id_pk: bool = False
    allow_destructive: bool = False
    new_columns: list[ExcelNewColumnSpec] = []
    mappings: list[ExcelColumnMapping] = []


class ExcelImportResult(CamelModel):
    table_name: str
    created_table: bool
    inserted_rows: int
    ddl: str | None = None


class ContentSearchMatch(CamelModel):
    source: Literal["file", "query"]
    id_or_path: str
    title: str
    line: int
    snippet: str
    connection_id: str | None = None


class ActiveSessionEntry(CamelModel):
    session_id: str
    connection_id: str
    connection_name: str
    driver: DriverKind
    host: str | None = None
    database: str | None = None
    kind: Literal["operation", "transaction"]
    status: Literal["running", "in_transaction"]
    started_at: str
    duration_ms: int
    pending_statements: int = 0
    query_id: str | None = None


class ConnectionPoolSummary(CamelModel):
    connection_id: str
    connection_name: str
    driver: DriverKind
    active_count: int
    max_concurrent: int
    in_transaction: bool = False


class ActiveConnectionsSnapshot(CamelModel):
    max_concurrent_per_connection: int
    sessions: list[ActiveSessionEntry]
    connections: list[ConnectionPoolSummary]


class SnapshotSummary(CamelModel):
    id: str
    block_id: str
    page_id: str
    notebook_name: str = "Notebook"
    page_title: str = "Page"
    block_title: str = "Query"
    created_at: str
    columns: list[str]
    total_rows: int
    execution_time_ms: int | None = None
    sql: str = ""
    connection_id: str | None = None
    database: str | None = None


TransferStrategy = Literal["create", "drop_create", "append", "truncate_insert", "replace"]


class InferColumnsRequest(CamelModel):
    columns: list[str]
    rows: list[list[Any]]
    driver: DriverKind = "mariadb"


class RowsTransferRequest(CamelModel):
    target_connection_id: str
    target_database: str | None = None
    target_table: str
    strategy: TransferStrategy = "create"
    auto_id_pk: bool = False
    batch_size: int = 500
    columns: list[str]
    rows: list[list[Any]]
    allow_destructive: bool = False
    new_columns: list[ExcelNewColumnSpec] = []
    mappings: list[ExcelColumnMapping] = []


class TableTransferRequest(CamelModel):
    source_connection_id: str
    source_database: str | None = None
    source_table: str
    target_connection_id: str
    target_database: str | None = None
    target_table: str
    strategy: TransferStrategy = "create"
    auto_id_pk: bool = False
    batch_size: int = 500
    clone_source_ddl: bool = False
    disable_foreign_keys: bool = False
    disable_unique_checks: bool = False
    insert_ignore: bool = False
    mode: Literal["realtime", "background"] = "realtime"
    allow_destructive: bool = False
    new_columns: list[ExcelNewColumnSpec] = []
    mappings: list[ExcelColumnMapping] = []


class TransferResult(CamelModel):
    job_id: str
    table_name: str
    strategy: TransferStrategy
    inserted_rows: int
    ddl: str | None = None


class BackgroundJob(CamelModel):
    id: str
    kind: Literal["transfer", "excel_import", "sql_import", "query", "export", "backup", "dump", "task_list"]
    title: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    progress: int = 0
    processed_rows: int = 0
    total_rows: int = 0
    detail: str = ""
    started_at: str
    finished_at: str | None = None
    duration_ms: int = 0
    query_id: str | None = None
    task_kind: Literal["transfer", "export", "import", "backup", "dump"] | None = None
    task_config: dict[str, Any] | None = None


TaskKind = Literal["transfer", "export", "import", "backup", "dump"]
ExecutionMode = Literal["realtime", "background"]


class AutoExecuteConfig(CamelModel):
    enabled: bool = False
    schedule_type: Literal["manual", "interval", "startup", "daily", "weekly", "monthly", "cron"] = "manual"
    interval_minutes: int = 60
    hour: int = 0
    minute: int = 0
    days_of_week: list[int] = []
    days_of_month: list[int] = []
    cron_expression: str = ""


class SavedTask(CamelModel):
    id: str
    name: str
    kind: TaskKind
    description: str = ""
    config: dict[str, Any] = {}
    execution_mode: ExecutionMode = "background"
    auto_execute: AutoExecuteConfig = AutoExecuteConfig()
    created_at: str
    updated_at: str
    last_run_at: str | None = None
    last_status: str | None = None
    last_message: str | None = None


class SavedTaskCreate(CamelModel):
    name: str
    kind: TaskKind
    description: str = ""
    config: dict[str, Any] = {}
    execution_mode: ExecutionMode = "background"
    auto_execute: AutoExecuteConfig = AutoExecuteConfig()


class SavedTaskUpdate(CamelModel):
    name: str | None = None
    description: str | None = None
    config: dict[str, Any] | None = None
    execution_mode: ExecutionMode | None = None
    auto_execute: AutoExecuteConfig | None = None


class TaskListStep(CamelModel):
    task_id: str
    enabled: bool = True
    order: int = 0


class TaskList(CamelModel):
    id: str
    name: str
    description: str = ""
    stop_on_error: bool = True
    execution_mode: ExecutionMode = "background"
    auto_execute: AutoExecuteConfig = AutoExecuteConfig()
    steps: list[TaskListStep] = []
    created_at: str
    updated_at: str
    last_run_at: str | None = None
    last_status: str | None = None
    last_message: str | None = None


class TaskListCreate(CamelModel):
    name: str
    description: str = ""
    stop_on_error: bool = True
    execution_mode: ExecutionMode = "background"
    auto_execute: AutoExecuteConfig = AutoExecuteConfig()
    steps: list[TaskListStep] = []


class TaskListUpdate(CamelModel):
    name: str | None = None
    description: str | None = None
    stop_on_error: bool | None = None
    execution_mode: ExecutionMode | None = None
    auto_execute: AutoExecuteConfig | None = None
    steps: list[TaskListStep] | None = None


class TaskRunRequest(CamelModel):
    mode: ExecutionMode | None = None
    allow_destructive: bool = False


class ToolRunResult(CamelModel):
    job_id: str
    status: str
    message: str
    output_path: str | None = None
    rows_processed: int = 0
    details: list[str] = []


class MultiTransferRequest(CamelModel):
    source_connection_id: str
    source_database: str | None = None
    tables: list[str]
    target_connection_id: str
    target_database: str | None = None
    strategy: TransferStrategy = "create"
    table_prefix: str = ""
    batch_size: int = 500
    disable_foreign_keys: bool = False
    disable_unique_checks: bool = False
    insert_ignore: bool = False
    allow_destructive: bool = False
    mode: ExecutionMode = "background"


class ExportToolRequest(CamelModel):
    connection_id: str
    database: str | None = None
    tables: list[str] = []
    sql: str | None = None
    format: Literal["csv", "json", "xlsx", "sql"] = "csv"
    output_path: str
    include_headers: bool = True
    mode: ExecutionMode = "background"


class BackupDatabaseTarget(CamelModel):
    database: str | None = None
    all_tables: bool = True
    tables: list[str] = []


class BackupToolRequest(CamelModel):
    connection_id: str
    database: str | None = None
    tables: list[str] = []
    databases: list[BackupDatabaseTarget] = []
    output_path: str
    output_mode: Literal["single_file", "per_database"] = "single_file"
    compression: Literal["none", "zip", "gzip"] = "zip"
    add_timestamp: bool = True
    include_create_database: bool = True
    include_schema: bool = True
    include_data: bool = True
    drop_before_create: bool = True
    if_not_exists: bool = False
    include_indexes: bool = True
    include_triggers: bool = True
    include_views: bool = True
    include_routines: bool = False
    include_events: bool = False
    disable_foreign_keys: bool = True
    single_transaction: bool = True
    lock_tables: bool = False
    insert_mode: Literal["extended", "single", "insert_ignore", "replace"] = "extended"
    insert_batch_size: int = 200
    complete_inserts: bool = True
    hex_blob: bool = True
    compress_zip: bool = True
    mode: ExecutionMode = "background"


class DumpToolRequest(CamelModel):
    connection_id: str
    database: str | None = None
    tables: list[str] = []
    databases: list[BackupDatabaseTarget] = []
    output_path: str
    output_mode: Literal["single_file", "per_database"] = "single_file"
    compression: Literal["none", "zip", "gzip"] = "none"
    add_timestamp: bool = False
    include_create_database: bool = True
    drop_table: bool = True
    create_table: bool = True
    if_not_exists: bool = False
    include_data: bool = True
    include_triggers: bool = True
    include_views: bool = True
    include_routines: bool = False
    include_events: bool = False
    insert_batch_size: int = 200
    insert_mode: Literal["extended", "single", "insert_ignore", "replace"] = "extended"
    complete_inserts: bool = True
    hex_blob: bool = True
    disable_foreign_keys: bool = True
    single_transaction: bool = False
    lock_tables: bool = False
    mode: ExecutionMode = "background"


class SqlImportRequest(CamelModel):
    connection_id: str
    database: str | None = None
    file_path: str
    continue_on_error: bool = False
    disable_foreign_keys: bool = True
    allow_destructive: bool = False
    mode: ExecutionMode = "background"


class WorkspaceState(CamelModel):
    tabs: list[dict[str, Any]] = []
    active_tab_id: str | None = None
    active_connection_id: str | None = None
    layout_panels: list[dict[str, Any]] = []
    layout_sizes: dict[str, int] = {}
    explorer_expanded_conns: list[str] = []
    explorer_expanded_dbs: list[str] = []
    theme: dict[str, Any] = {}
