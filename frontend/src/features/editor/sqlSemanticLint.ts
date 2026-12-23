import type { Diagnostic } from "@codemirror/lint";
import type { ConnectionSchemaCache } from "@/lib/api";
import { splitStatementRanges } from "./sqlStatements";
import {
  extractCtes,
  extractTableRefs,
  resolveColumnsForRef,
  stripLiteralsAndComments,
} from "./sqlCompletion";

function cleanIdent(raw: string): string {
  return raw.replace(/[`"]/g, "").trim();
}

/**
 * Validates database, table, alias, and column references against the cached schema.
 */
export function lintSqlSemantics(
  docText: string,
  schema: ConnectionSchemaCache | null,
  activeDb?: string,
  onMissingColumns?: (database: string | undefined, table: string) => void,
  onMissingTables?: (database: string) => void,
): Diagnostic[] {
  if (!schema || schema.databases.length === 0 || !docText.trim()) return [];

  const diagnostics: Diagnostic[] = [];
  const ranges = splitStatementRanges(docText);

  for (const range of ranges) {
    const rawStmt = docText.slice(range.from, range.to);
    if (!rawStmt.trim()) continue;
    const cleaned = stripLiteralsAndComments(rawStmt);
    const ctes = extractCtes(cleaned);
    const cteNames = new Set(ctes.map((c) => c.name.toLowerCase()));
    const { aliasMap } = extractTableRefs(cleaned);

    // Track character spans of table names in FROM/JOIN/UPDATE/INTO so we don't double-check them as column qualifiers
    const tableSpanKeys = new Set<string>();

    // 1. Validate databases & tables in FROM / JOIN / UPDATE / INTO / USE
    const tableClauseRegex =
      /\b(?:FROM|(?:(?:LEFT|RIGHT|INNER|OUTER|CROSS|FULL|NATURAL|STRAIGHT_)\s+)?JOIN|UPDATE|INTO)\s+([`"\w]+(?:\.[`"\w]+)*)/gi;
    let tMatch: RegExpExecArray | null;
    while ((tMatch = tableClauseRegex.exec(cleaned)) !== null) {
      const fullToken = tMatch[1];
      if (!fullToken || fullToken.endsWith(".")) continue;
      const tokenStart = tMatch.index + tMatch[0].lastIndexOf(fullToken);
      const tokenEnd = tokenStart + fullToken.length;
      tableSpanKeys.add(`${tokenStart}:${tokenEnd}`);

      const parts = fullToken.split(".");
      if (parts.length >= 2) {
        const rawDb = cleanIdent(parts[parts.length - 2]);
        const rawTbl = cleanIdent(parts[parts.length - 1]);
        const dbOffset = rawStmt.indexOf(parts[parts.length - 2], tokenStart);
        const tblOffset = rawStmt.indexOf(parts[parts.length - 1], dbOffset + parts[parts.length - 2].length);

        const matchedDb =
          schema.databases.find((d) => d.toLowerCase() === rawDb.toLowerCase()) ??
          Object.keys(schema.tablesByDatabase).find((d) => d.toLowerCase() === rawDb.toLowerCase());

        if (!matchedDb) {
          diagnostics.push({
            from: range.from + (dbOffset >= 0 ? dbOffset : tokenStart),
            to: range.from + (dbOffset >= 0 ? dbOffset + parts[parts.length - 2].length : tokenEnd),
            severity: "error",
            message: `Database '${rawDb}' does not exist.`,
          });
          continue;
        }

        const tables = schema.tablesByDatabase[matchedDb];
        if (!tables || tables.length === 0) {
          onMissingTables?.(matchedDb);
          continue;
        }

        const matchedTable = tables.find((t) => t.toLowerCase() === rawTbl.toLowerCase());
        if (!matchedTable) {
          diagnostics.push({
            from: range.from + (tblOffset >= 0 ? tblOffset : tokenStart),
            to: range.from + (tblOffset >= 0 ? tblOffset + parts[parts.length - 1].length : tokenEnd),
            severity: "error",
            message: `Table '${matchedDb}.${rawTbl}' does not exist.`,
          });
        }
      } else {
        const rawTbl = cleanIdent(fullToken);
        if (cteNames.has(rawTbl.toLowerCase())) continue;

        if (activeDb) {
          const matchedDb =
            schema.databases.find((d) => d.toLowerCase() === activeDb.toLowerCase()) ?? activeDb;
          const tables = schema.tablesByDatabase[matchedDb];
          if (tables && tables.length > 0) {
            const matchedTable = tables.find((t) => t.toLowerCase() === rawTbl.toLowerCase());
            if (!matchedTable) {
              diagnostics.push({
                from: range.from + tokenStart,
                to: range.from + tokenEnd,
                severity: "error",
                message: `Table '${rawTbl}' does not exist in '${matchedDb}'.`,
              });
            }
          }
        }
      }
    }

    // 2. Validate qualified column references (e.g. `c.col`, `db.tbl.col`)
    const qualRegex = /([`"\w]+)\.([`"\w]+)(?:\.([`"\w]+))?/g;
    let qMatch: RegExpExecArray | null;
    while ((qMatch = qualRegex.exec(cleaned)) !== null) {
      const mStart = qMatch.index;
      const mEnd = mStart + qMatch[0].length;

      // Skip numeric decimals like 1.5
      if (/^\d+$/.test(qMatch[1]) && /^\d+$/.test(qMatch[2])) continue;

      // Skip tokens that are the table reference itself in FROM/JOIN/UPDATE/INTO
      let insideTableSpan = false;
      for (const span of tableSpanKeys) {
        const [sFrom, sTo] = span.split(":").map(Number);
        if (mStart >= sFrom && mEnd <= sTo) {
          insideTableSpan = true;
          break;
        }
      }
      if (insideTableSpan) continue;

      if (qMatch[3]) {
        // 3-part: db.table.col
        const dbName = cleanIdent(qMatch[1]);
        const tblName = cleanIdent(qMatch[2]);
        const colName = cleanIdent(qMatch[3]);
        const colStart = mEnd - qMatch[3].length;

        const cols = resolveColumnsForRef(
          schema,
          { raw: `${dbName}.${tblName}`, db: dbName, table: tblName },
          activeDb,
          onMissingColumns,
        );
        if (cols && !cols.some((c) => c.name.toLowerCase() === colName.toLowerCase())) {
          diagnostics.push({
            from: range.from + colStart,
            to: range.from + mEnd,
            severity: "error",
            message: `Column '${colName}' does not exist in '${dbName}.${tblName}'.`,
          });
        }
        continue;
      }

      // 2-part: qualifier.col
      const qualifier = cleanIdent(qMatch[1]);
      const colName = cleanIdent(qMatch[2]);
      const colStart = mEnd - qMatch[2].length;
      const ref = aliasMap.get(qualifier.toLowerCase());

      if (ref) {
        const cte = ctes.find((c) => c.name.toLowerCase() === ref.table.toLowerCase());
        if (cte) {
          if (cte.columns.length > 0 && !cte.columns.some((c) => c.toLowerCase() === colName.toLowerCase())) {
            diagnostics.push({
              from: range.from + colStart,
              to: range.from + mEnd,
              severity: "error",
              message: `Column '${colName}' does not exist in CTE '${cte.name}'.`,
            });
          }
          continue;
        }

        const cols = resolveColumnsForRef(schema, ref, activeDb, onMissingColumns);
        if (cols && !cols.some((c) => c.name.toLowerCase() === colName.toLowerCase())) {
          diagnostics.push({
            from: range.from + colStart,
            to: range.from + mEnd,
            severity: "error",
            message: `Column '${colName}' does not exist in '${ref.raw}'.`,
          });
        }
      } else {
        // Not an alias/table in FROM/JOIN — check if it's a database name
        const isDb =
          schema.databases.some((d) => d.toLowerCase() === qualifier.toLowerCase()) ||
          Object.keys(schema.tablesByDatabase).some((d) => d.toLowerCase() === qualifier.toLowerCase());
        if (!isDb) {
          diagnostics.push({
            from: range.from + mStart,
            to: range.from + mStart + qMatch[1].length,
            severity: "warning",
            message: `Unknown table or alias '${qualifier}'.`,
          });
        }
      }
    }
  }

  return diagnostics;
}
