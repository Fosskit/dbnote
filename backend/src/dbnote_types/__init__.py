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
    kind: Literal["transfer", "excel_import", "query", "export"]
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
