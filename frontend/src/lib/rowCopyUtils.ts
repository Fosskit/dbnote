export function formatCellText(val: unknown): string {
  if (val === null || val === undefined) return "NULL";
  return String(val);
}

export function sqlLiteral(val: unknown): string {
  if (val === null || val === undefined) return "NULL";
  if (typeof val === "number" && Number.isFinite(val)) return String(val);
  if (typeof val === "boolean") return val ? "TRUE" : "FALSE";
  return `'${String(val).replace(/'/g, "''")}'`;
}

export function formatRowAsJson(columns: string[], row: unknown[]): string {
  const obj: Record<string, unknown> = {};
  columns.forEach((col, i) => {
    obj[col] = row[i] ?? null;
  });
  return JSON.stringify(obj, null, 2);
}

function escapeCsvCell(val: unknown): string {
  if (val === null || val === undefined) return "";
  const str = String(val);
  return /[",\n\r]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str;
}

export function formatRowAsCsv(columns: string[], row: unknown[]): string {
  const header = columns.map(escapeCsvCell).join(",");
  const values = columns.map((_, i) => escapeCsvCell(row[i])).join(",");
  return `${header}\n${values}`;
}

export function formatRowAsSqlInsert(tableName: string, columns: string[], row: unknown[]): string {
  const cols = columns.join(", ");
  const vals = columns.map((_, i) => sqlLiteral(row[i])).join(", ");
  return `INSERT INTO ${tableName} (${cols}) VALUES (${vals});`;
}
