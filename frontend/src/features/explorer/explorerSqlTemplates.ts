import type { DriverKind, TableColumnInfo } from "@/lib/api";

export function quoteIdent(name: string, driver: DriverKind): string {
  if (driver === "mariadb" || driver === "mysql" || driver === "clickhouse") {
    return `\`${name.replace(/`/g, "``")}\``;
  }
  return `"${name.replace(/"/g, '""')}"`;
}

export function buildQualifiedTable(db: string | undefined, tbl: string, driver: DriverKind): string {
  const qTbl = quoteIdent(tbl, driver);
  if (!db || driver === "sqlite" || driver === "redis") return qTbl;
  return `${quoteIdent(db, driver)}.${qTbl}`;
}

export function buildCreateDatabaseSql(dbName: string, driver: DriverKind): string {
  return `CREATE DATABASE ${quoteIdent(dbName, driver)};`;
}

export function buildDropDatabaseSql(dbName: string, driver: DriverKind): string {
  return `DROP DATABASE ${quoteIdent(dbName, driver)};`;
}

export function buildCreateTableTemplate(db: string, driver: DriverKind): string {
  const qDb = driver !== "sqlite" ? `${quoteIdent(db, driver)}.` : "";
  const qTbl = quoteIdent("new_table", driver);
  return `CREATE TABLE ${qDb}${qTbl} (\n  id INTEGER PRIMARY KEY,\n  name VARCHAR(255) NOT NULL,\n  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP\n);\n`;
}

export function buildSelectTemplate(db: string | undefined, tbl: string, driver: DriverKind): string {
  return `SELECT *\nFROM ${buildQualifiedTable(db, tbl, driver)}\nLIMIT 100;\n`;
}

export function buildSelectWhereTemplate(
  db: string | undefined,
  tbl: string,
  driver: DriverKind,
  cols: TableColumnInfo[],
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  const firstCol = cols[0]?.name ?? "id";
  return `SELECT *\nFROM ${fq}\nWHERE ${quoteIdent(firstCol, driver)} = :${firstCol}\nLIMIT 100;\n`;
}

export function buildDuplicateTableSql(
  db: string | undefined,
  tbl: string,
  newName: string,
  driver: DriverKind,
  includeData: boolean,
): string {
  const oldFq = buildQualifiedTable(db, tbl, driver);
  const newFq = buildQualifiedTable(db, newName, driver);
  if (!includeData && (driver === "mariadb" || driver === "mysql")) {
    return `CREATE TABLE ${newFq} LIKE ${oldFq};`;
  }
  if (driver === "clickhouse") {
    return includeData
      ? `CREATE TABLE ${newFq} AS ${oldFq};\nINSERT INTO ${newFq} SELECT * FROM ${oldFq};`
      : `CREATE TABLE ${newFq} AS ${oldFq};`;
  }
  if (!includeData) {
    return `CREATE TABLE ${newFq} AS SELECT * FROM ${oldFq} WHERE 1 = 0;`;
  }
  return `CREATE TABLE ${newFq} AS SELECT * FROM ${oldFq};`;
}

export function buildCountTemplate(db: string | undefined, tbl: string, driver: DriverKind): string {
  return `SELECT COUNT(*) AS total_rows\nFROM ${buildQualifiedTable(db, tbl, driver)};\n`;
}

export function buildInsertTemplate(
  db: string | undefined,
  tbl: string,
  driver: DriverKind,
  cols: TableColumnInfo[],
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  const colNames = cols.map((c) => quoteIdent(c.name, driver));
  const placeholders = cols.map((c) => (c.nullable ? "NULL" : `:${c.name}`));
  return colNames.length > 0
    ? `INSERT INTO ${fq} (${colNames.join(", ")})\nVALUES (${placeholders.join(", ")});\n`
    : `INSERT INTO ${fq} (col1, col2)\nVALUES ('val1', 'val2');\n`;
}

export function buildUpdateTemplate(
  db: string | undefined,
  tbl: string,
  driver: DriverKind,
  cols: TableColumnInfo[],
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  const pk = cols.find((c) => c.primaryKey)?.name ?? cols[0]?.name ?? "id";
  const nonPk = cols.filter((c) => c.name !== pk).slice(0, 4);
  const sets = (nonPk.length > 0 ? nonPk : cols.slice(0, 2)).map(
    (c) => `${quoteIdent(c.name, driver)} = :${c.name}`,
  );
  return `UPDATE ${fq}\nSET ${sets.length > 0 ? sets.join(", ") : "col1 = :val1"}\nWHERE ${quoteIdent(pk, driver)} = :${pk};\n`;
}

export function buildDeleteTemplate(
  db: string | undefined,
  tbl: string,
  driver: DriverKind,
  cols: TableColumnInfo[],
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  const pk = cols.find((c) => c.primaryKey)?.name ?? cols[0]?.name ?? "id";
  return `DELETE FROM ${fq}\nWHERE ${quoteIdent(pk, driver)} = :${pk};\n`;
}

export function buildSelectDistinctTemplate(
  db: string | undefined,
  tbl: string,
  col: string,
  driver: DriverKind,
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  const qCol = quoteIdent(col, driver);
  return `SELECT DISTINCT ${qCol}\nFROM ${fq}\nORDER BY ${qCol}\nLIMIT 100;\n`;
}

export function buildRenameTableSql(
  db: string,
  oldName: string,
  newName: string,
  driver: DriverKind,
): string {
  const oldFq = buildQualifiedTable(db, oldName, driver);
  const newTarget =
    driver === "sqlite" ? quoteIdent(newName, driver) : buildQualifiedTable(db, newName, driver);
  if (driver === "clickhouse") {
    return `RENAME TABLE ${oldFq} TO ${newTarget};`;
  }
  return `ALTER TABLE ${oldFq} RENAME TO ${newTarget};`;
}

export function buildTruncateTableSql(
  db: string | undefined,
  tbl: string,
  driver: DriverKind,
): string {
  const fq = buildQualifiedTable(db, tbl, driver);
  return driver === "sqlite" ? `DELETE FROM ${fq};` : `TRUNCATE TABLE ${fq};`;
}

export function buildDropTableSql(db: string | undefined, tbl: string, driver: DriverKind): string {
  return `DROP TABLE ${buildQualifiedTable(db, tbl, driver)};`;
}

export function buildDropColumnSql(
  db: string | undefined,
  tbl: string,
  col: string,
  driver: DriverKind,
): string {
  return `ALTER TABLE ${buildQualifiedTable(db, tbl, driver)} DROP COLUMN ${quoteIdent(col, driver)};`;
}

export function buildRedisDelCommand(key: string): string {
  if (/[\r\n]/.test(key)) {
    throw new Error("Redis key cannot contain newline characters.");
  }
  const escaped = key.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  return `DEL "${escaped}"`;
}
