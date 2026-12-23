import type { Completion, CompletionContext, CompletionResult } from "@codemirror/autocomplete";
import type { ConnectionSchemaCache, TableColumnInfo } from "@/lib/api";
import { statementRangeAtCursor } from "./sqlStatements";

export interface TableRef {
  raw: string;
  db?: string;
  table: string;
  alias?: string;
}

export interface CteDef {
  name: string;
  columns: string[];
}

type SqlClauseContext =
  | "STATEMENT_START"
  | "EXPECT_TABLE"
  | "AFTER_TABLE"
  | "EXPECT_COLUMN"
  | "AFTER_COLUMN_IN_EXPR"
  | "AFTER_ORDER_DIR"
  | "AFTER_LIMIT";

const RESERVED_KEYWORDS = new Set([
  "SELECT",
  "DISTINCT",
  "FROM",
  "WHERE",
  "AND",
  "OR",
  "NOT",
  "IN",
  "IS",
  "NULL",
  "AS",
  "ON",
  "USING",
  "JOIN",
  "INNER",
  "LEFT",
  "RIGHT",
  "FULL",
  "OUTER",
  "CROSS",
  "NATURAL",
  "STRAIGHT_JOIN",
  "GROUP",
  "BY",
  "ORDER",
  "HAVING",
  "LIMIT",
  "OFFSET",
  "UNION",
  "ALL",
  "EXCEPT",
  "INTERSECT",
  "INSERT",
  "INTO",
  "VALUES",
  "UPDATE",
  "SET",
  "DELETE",
  "CREATE",
  "ALTER",
  "DROP",
  "TABLE",
  "WITH",
  "CASE",
  "WHEN",
  "THEN",
  "ELSE",
  "END",
  "LIKE",
  "ILIKE",
  "BETWEEN",
  "EXISTS",
  "ASC",
  "DESC",
  "WINDOW",
  "QUALIFY",
  "FOR",
  "LOCK",
  "SHOW",
  "DESCRIBE",
  "EXPLAIN",
]);

const STATEMENT_START_KEYWORDS = [
  "SELECT",
  "WITH",
  "INSERT INTO",
  "UPDATE",
  "DELETE FROM",
  "CREATE TABLE",
  "ALTER TABLE",
  "DROP TABLE",
  "SHOW TABLES",
  "DESCRIBE",
  "EXPLAIN",
];

const SELECT_FUNCTIONS = [
  "COUNT(*)",
  "COUNT(",
  "SUM(",
  "AVG(",
  "MIN(",
  "MAX(",
  "COALESCE(",
  "CONCAT(",
  "LOWER(",
  "UPPER(",
  "DATE(",
  "NOW()",
  "CAST(",
  "CASE WHEN",
];

const EXPR_KEYWORDS = [
  "AND",
  "OR",
  "NOT",
  "IN",
  "NOT IN",
  "IS NULL",
  "IS NOT NULL",
  "BETWEEN",
  "LIKE",
  "EXISTS",
  "CASE",
  "TRUE",
  "FALSE",
  "NULL",
];

const AFTER_TABLE_KEYWORDS = [
  "WHERE",
  "JOIN",
  "LEFT JOIN",
  "INNER JOIN",
  "RIGHT JOIN",
  "CROSS JOIN",
  "ON",
  "GROUP BY",
  "ORDER BY",
  "HAVING",
  "LIMIT",
  "AS",
  "UNION",
  "UNION ALL",
];

const AFTER_COLUMN_KEYWORDS = [
  "=",
  "!=",
  "IN",
  "NOT IN",
  "IS NULL",
  "IS NOT NULL",
  "LIKE",
  "BETWEEN",
  "AND",
  "OR",
  "ORDER BY",
  "GROUP BY",
  "HAVING",
  "LIMIT",
];

/**
 * Replaces string literals and SQL comments with spaces while keeping indices aligned.
 */
export function stripLiteralsAndComments(sql: string): string {
  let out = "";
  let i = 0;
  const n = sql.length;
  while (i < n) {
    const ch = sql[i];
    const next = sql[i + 1];
    if (ch === "-" && next === "-") {
      out += "  ";
      i += 2;
      while (i < n && sql[i] !== "\n") {
        out += " ";
        i++;
      }
      continue;
    }
    if (ch === "/" && next === "*") {
      out += "  ";
      i += 2;
      while (i < n && !(sql[i] === "*" && sql[i + 1] === "/")) {
        out += sql[i] === "\n" ? "\n" : " ";
        i++;
      }
      if (i < n) {
        out += "  ";
        i += 2;
      }
      continue;
    }
    if (ch === "'" || ch === '"') {
      const quote = ch;
      out += " ";
      i++;
      while (i < n) {
        if (sql[i] === "\\" && i + 1 < n) {
          out += "  ";
          i += 2;
          continue;
        }
        if (sql[i] === quote) {
          out += " ";
          i++;
          if (sql[i] === quote) {
            out += " ";
            i++;
            continue;
          }
          break;
        }
        out += sql[i] === "\n" ? "\n" : " ";
        i++;
      }
      continue;
    }
    out += ch;
    i++;
  }
  return out;
}

function cleanIdent(raw: string): string {
  return raw.replace(/[`"]/g, "").trim();
}

function parseTableRef(rawToken: string, alias?: string): TableRef {
  const cleaned = cleanIdent(rawToken);
  const parts = cleaned.split(".").filter(Boolean);
  const table = parts.length > 0 ? parts[parts.length - 1] : cleaned;
  const db = parts.length > 1 ? parts[parts.length - 2] : undefined;
  const validAlias = alias && !RESERVED_KEYWORDS.has(alias.toUpperCase()) ? cleanIdent(alias) : undefined;
  return { raw: cleaned, db, table, alias: validAlias };
}

export function extractCtes(cleanedStmt: string): CteDef[] {
  const ctes: CteDef[] = [];
  const cteRegex = /(?:^|\bWITH\b|,)\s*([A-Za-z_]\w*)\s*(?:\(([^)]+)\))?\s+AS\s*\(/gi;
  let match: RegExpExecArray | null;
  while ((match = cteRegex.exec(cleanedStmt)) !== null) {
    const name = match[1];
    if (RESERVED_KEYWORDS.has(name.toUpperCase())) continue;
    const explicitCols = match[2]
      ? match[2]
          .split(",")
          .map((c) => cleanIdent(c))
          .filter(Boolean)
      : [];
    ctes.push({ name, columns: explicitCols });
  }
  return ctes;
}

export function extractTableRefs(cleanedStmt: string): { refs: TableRef[]; aliasMap: Map<string, TableRef> } {
  const refs: TableRef[] = [];
  const aliasMap = new Map<string, TableRef>();

  const registerRef = (ref: TableRef) => {
    refs.push(ref);
    aliasMap.set(ref.raw.toLowerCase(), ref);
    aliasMap.set(ref.table.toLowerCase(), ref);
    if (ref.alias) {
      aliasMap.set(ref.alias.toLowerCase(), ref);
    }
  };

  // Match FROM / JOIN / UPDATE / INTO table [AS alias]
  const clauseRegex =
    /\b(?:FROM|(?:(?:LEFT|RIGHT|INNER|OUTER|CROSS|FULL|NATURAL|STRAIGHT_)\s+)?JOIN|UPDATE|INTO)\s+([`"\w]+(?:\.[`"\w]+)*)(?:\s+(?:AS\s+)?([`"\w]+))?/gi;
  let match: RegExpExecArray | null;
  while ((match = clauseRegex.exec(cleanedStmt)) !== null) {
    const rawTable = match[1];
    if (!rawTable || rawTable.startsWith("(") || rawTable.endsWith(".")) continue;
    const ref = parseTableRef(rawTable, match[2]);
    if (!RESERVED_KEYWORDS.has(ref.table.toUpperCase())) {
      registerRef(ref);
    }
  }

  // Match comma-joined tables inside FROM ... (before WHERE/JOIN/GROUP/ORDER/HAVING/LIMIT/;)
  const fromBlocks = cleanedStmt.matchAll(/\bFROM\s+([\s\S]*?)(?=\b(?:WHERE|GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|UNION|EXCEPT|INTERSECT)\b|;|$)/gi);
  for (const block of fromBlocks) {
    const body = block[1];
    // Split top-level commas (outside parens)
    let depth = 0;
    let start = 0;
    const parts: string[] = [];
    for (let i = 0; i < body.length; i++) {
      if (body[i] === "(") depth++;
      else if (body[i] === ")") depth = Math.max(0, depth - 1);
      else if (body[i] === "," && depth === 0) {
        parts.push(body.slice(start, i));
        start = i + 1;
      }
    }
    parts.push(body.slice(start));

    // Skip first item (already handled by clauseRegex) and parse subsequent comma-separated tables
    for (let idx = 1; idx < parts.length; idx++) {
      const seg = parts[idx].trim();
      const m = /^([`"\w]+(?:\.[`"\w]+)*)(?:\s+(?:AS\s+)?([`"\w]+))?/.exec(seg);
      if (m) {
        const ref = parseTableRef(m[1], m[2]);
        if (!RESERVED_KEYWORDS.has(ref.table.toUpperCase())) {
          registerRef(ref);
        }
      }
    }
  }

  return { refs, aliasMap };
}

function findColumnsCaseInsensitive(
  columnsByTable: Record<string, TableColumnInfo[]>,
  key: string,
): TableColumnInfo[] | undefined {
  if (columnsByTable[key]) return columnsByTable[key];
  const lower = key.toLowerCase();
  for (const [k, cols] of Object.entries(columnsByTable)) {
    if (k.toLowerCase() === lower) return cols;
  }
  return undefined;
}

export function resolveColumnsForRef(
  schema: ConnectionSchemaCache,
  ref: TableRef,
  activeDb: string | undefined,
  onMissingColumns?: (database: string | undefined, table: string) => void,
): TableColumnInfo[] | undefined {
  const candidates: string[] = [];
  if (ref.db) {
    candidates.push(`${ref.db}.${ref.table}`);
  } else if (activeDb) {
    candidates.push(`${activeDb}.${ref.table}`, ref.table);
  } else {
    candidates.push(ref.table);
  }

  for (const key of candidates) {
    const found = findColumnsCaseInsensitive(schema.columnsByTable, key);
    if (found) return found;
  }

  // Fallback: match any *.table in cache when db wasn't specified
  if (!ref.db) {
    const suffix = `.${ref.table.toLowerCase()}`;
    for (const [k, cols] of Object.entries(schema.columnsByTable)) {
      if (k.toLowerCase().endsWith(suffix) || k.toLowerCase() === ref.table.toLowerCase()) {
        return cols;
      }
    }
  }

  // Trigger background fetch only for known databases/tables that aren't cached yet
  const targetDb = ref.db ?? activeDb;
  const knownDb = targetDb ? schema.databases.find((d) => d.toLowerCase() === targetDb.toLowerCase()) : undefined;
  const tablesInDb = knownDb ? schema.tablesByDatabase[knownDb] : undefined;
  const isKnownTable = Boolean(
    tablesInDb && tablesInDb.some((t) => t.toLowerCase() === ref.table.toLowerCase()),
  );

  if (knownDb && (!tablesInDb || isKnownTable)) {
    onMissingColumns?.(knownDb, ref.table);
  }
  return undefined;
}

function detectSqlClause(beforeCursor: string): SqlClauseContext {
  // Trim trailing partial identifier being typed so we inspect what precedes it
  const withoutPartial = beforeCursor.replace(/[`"\w.]+$/, "").trimEnd();
  if (!withoutPartial) return "STATEMENT_START";

  const upper = withoutPartial.toUpperCase();

  // Right after LIMIT or OFFSET
  if (/\b(?:LIMIT|OFFSET)\s*$/.test(upper)) return "AFTER_LIMIT";
  if (/\bLIMIT\s+\d+\s*$/.test(upper)) return "AFTER_LIMIT";

  // Inside ORDER BY
  if (/\bORDER\s+BY\s+(?:[`"\w.]+\s*,\s*)*[`"\w.]+\s*$/.test(upper)) return "AFTER_ORDER_DIR";
  if (/\bORDER\s+BY\s+(?:[`"\w.]+\s*,\s*)*$/.test(upper)) return "EXPECT_COLUMN";

  // Inside GROUP BY
  if (/\bGROUP\s+BY\s+(?:[`"\w.]+\s*,\s*)*$/.test(upper)) return "EXPECT_COLUMN";

  // Right after FROM / JOIN / UPDATE / INTO / DESCRIBE / EXPLAIN / TRUNCATE
  if (/\b(?:FROM|(?:(?:LEFT|RIGHT|INNER|OUTER|CROSS|FULL|NATURAL|STRAIGHT_)\s+)?JOIN|UPDATE|INTO|DESCRIBE|EXPLAIN|TRUNCATE(?:\s+TABLE)?)\s*$/.test(upper)) {
    return "EXPECT_TABLE";
  }

  // Right after comma inside FROM clause (before WHERE/JOIN/GROUP/ORDER/HAVING/LIMIT)
  if (/,\s*$/.test(upper)) {
    const lastClause = Math.max(
      upper.lastIndexOf("FROM"),
      upper.lastIndexOf("SELECT"),
      upper.lastIndexOf("WHERE"),
      upper.lastIndexOf("GROUP BY"),
      upper.lastIndexOf("ORDER BY"),
      upper.lastIndexOf("HAVING"),
      upper.lastIndexOf("SET"),
    );
    if (lastClause !== -1 && lastClause === upper.lastIndexOf("FROM")) {
      return "EXPECT_TABLE";
    }
    return "EXPECT_COLUMN";
  }

  // After a table name (+ optional AS alias) in FROM or JOIN
  if (
    /\b(?:FROM|(?:(?:LEFT|RIGHT|INNER|OUTER|CROSS|FULL|NATURAL|STRAIGHT_)\s+)?JOIN)\s+[`"\w.]+(?:\s+(?:AS\s+)?[A-Za-z_]\w*)?\s*$/.test(
      upper,
    )
  ) {
    return "AFTER_TABLE";
  }

  // Right after comparison / expression operators or clause starters expecting columns
  if (
    /\b(?:SELECT|DISTINCT|WHERE|ON|HAVING|AND|OR|NOT|SET|WHEN|CASE|THEN|ELSE|LIKE|ILIKE|BETWEEN)\s*$/.test(upper) ||
    /[(=<>!+\-*/]\s*$/.test(upper)
  ) {
    return "EXPECT_COLUMN";
  }

  // After a column/identifier inside WHERE / ON / HAVING (e.g. `WHERE c.id <cursor>`)
  const lastWhere = Math.max(upper.lastIndexOf("WHERE"), upper.lastIndexOf("ON"), upper.lastIndexOf("HAVING"));
  const lastFrom = upper.lastIndexOf("FROM");
  if (lastWhere > lastFrom && /[`"\w]+\s*$/.test(upper)) {
    return "AFTER_COLUMN_IN_EXPR";
  }

  // Inside SELECT list before FROM
  const lastSelect = upper.lastIndexOf("SELECT");
  if (lastSelect > lastFrom && lastSelect > lastWhere) {
    return "EXPECT_COLUMN";
  }

  return "EXPECT_COLUMN";
}

function pushColumnsForRefs(
  options: Completion[],
  seenLabels: Set<string>,
  schema: ConnectionSchemaCache,
  refs: TableRef[],
  ctes: CteDef[],
  activeDb: string | undefined,
  includeQualifiedSuggestions: boolean,
  onMissingColumns?: (database: string | undefined, table: string) => void,
) {
  for (const ref of refs) {
    const cte = ctes.find((c) => c.name.toLowerCase() === ref.table.toLowerCase());
    if (cte) {
      for (const colName of cte.columns) {
        const label = includeQualifiedSuggestions && ref.alias ? `${ref.alias}.${colName}` : colName;
        if (!seenLabels.has(label.toLowerCase())) {
          seenLabels.add(label.toLowerCase());
          options.push({ label, type: "property", detail: `${cte.name} (CTE)`, boost: 98 });
        }
      }
      continue;
    }

    const cols = resolveColumnsForRef(schema, ref, activeDb, onMissingColumns);
    if (!cols) continue;

    const qualifier = ref.alias ?? ref.table;
    for (const col of cols) {
      if (includeQualifiedSuggestions && ref.alias) {
        const qLabel = `${qualifier}.${col.name}`;
        if (!seenLabels.has(qLabel.toLowerCase())) {
          seenLabels.add(qLabel.toLowerCase());
          options.push({
            label: qLabel,
            type: "property",
            detail: `${ref.raw} · ${col.dataType}${col.primaryKey ? " PK" : ""}`,
            boost: 99,
          });
        }
      }
      if (!seenLabels.has(col.name.toLowerCase())) {
        seenLabels.add(col.name.toLowerCase());
        options.push({
          label: col.name,
          type: "property",
          detail: `${ref.alias ? `${ref.alias} (${ref.table})` : ref.raw} · ${col.dataType}${col.primaryKey ? " PK" : ""}`,
          boost: 96,
        });
      }
    }
  }
}

export function createSqlCompletionSource(
  getSchema: () => ConnectionSchemaCache | null,
  getActiveDatabase: () => string | undefined,
  onMissingColumns?: (database: string | undefined, table: string) => void,
  onMissingTables?: (database: string) => void,
) {
  return (context: CompletionContext): CompletionResult | null => {
    const schema = getSchema();
    const activeDb = getActiveDatabase();
    const docText = context.state.doc.toString();
    const stmtRange = statementRangeAtCursor(docText, context.pos);
    const currentStmt = docText.slice(stmtRange.from, stmtRange.to);
    const cleanedStmt = stripLiteralsAndComments(currentStmt);
    const cursorInStmt = Math.max(0, context.pos - stmtRange.from);
    const beforeCursor = cleanedStmt.slice(0, cursorInStmt);

    const ctes = extractCtes(cleanedStmt);
    const { refs, aliasMap } = extractTableRefs(cleanedStmt);

    // 1. Qualified dot completion: `c.`, `dmit_claim.`, `dmit_claim.claims.`, `c.col`
    const dotMatch = context.matchBefore(/[`"\w]+(?:\.[`"\w]+)*\.[`"\w]*/);
    if (dotMatch) {
      if (!schema) return null;
      const cleaned = dotMatch.text.replace(/[`"]/g, "");
      const segments = cleaned.split(".");
      const partial = segments[segments.length - 1] ?? "";
      const from = dotMatch.to - partial.length;
      const options: Completion[] = [];
      const seen = new Set<string>();

      if (segments.length >= 3) {
        // e.g. db.table.partial -> ONLY columns from db.table
        const dbName = segments[segments.length - 3];
        const tableName = segments[segments.length - 2];
        const cols = resolveColumnsForRef(
          schema,
          { raw: `${dbName}.${tableName}`, db: dbName, table: tableName },
          activeDb,
          onMissingColumns,
        );
        if (cols) {
          for (const col of cols) {
            options.push({
              label: col.name,
              type: "property",
              detail: `${dbName}.${tableName} · ${col.dataType}${col.primaryKey ? " PK" : ""}`,
              boost: 100,
            });
          }
        }
      } else {
        // 2 segments: prefix.partial
        const prefix = segments[0];
        const lowerPrefix = prefix.toLowerCase();

        // Priority 1: Explicit alias or table referenced in current statement (`c.` -> columns of claims ONLY)
        const aliasedRef = aliasMap.get(lowerPrefix);
        const isExplicitAlias = Boolean(aliasedRef?.alias && aliasedRef.alias.toLowerCase() === lowerPrefix);
        const dbMatch =
          schema.databases.find((d) => d.toLowerCase() === lowerPrefix) ??
          Object.keys(schema.tablesByDatabase).find((d) => d.toLowerCase() === lowerPrefix);

        if (aliasedRef && (isExplicitAlias || !dbMatch)) {
          const cte = ctes.find((c) => c.name.toLowerCase() === aliasedRef.table.toLowerCase());
          if (cte) {
            for (const colName of cte.columns) {
              options.push({ label: colName, type: "property", detail: `${cte.name} (CTE)`, boost: 100 });
            }
          } else {
            const cols = resolveColumnsForRef(schema, aliasedRef, activeDb, onMissingColumns);
            if (cols) {
              for (const col of cols) {
                options.push({
                  label: col.name,
                  type: "property",
                  detail: `${aliasedRef.raw} · ${col.dataType}${col.primaryKey ? " PK" : ""}`,
                  boost: 100,
                });
              }
            }
          }
          if (options.length === 0) return null;
          return { from, options, validFor: /^\w*$/ };
        }

        // Priority 2: Database name (`ddmit_claim.` -> tables in ddmit_claim)
        if (dbMatch) {
          const tables = schema.tablesByDatabase[dbMatch];
          if (tables && tables.length > 0) {
            for (const tbl of tables) {
              if (!seen.has(tbl.toLowerCase())) {
                seen.add(tbl.toLowerCase());
                options.push({ label: tbl, type: "class", detail: `table (${dbMatch})`, boost: 95 });
              }
            }
          } else {
            onMissingTables?.(dbMatch);
          }
        }

        // Priority 3: Direct table name not aliased yet (`claims.` -> columns of claims)
        if (options.length === 0) {
          const cols = resolveColumnsForRef(
            schema,
            { raw: prefix, table: prefix },
            activeDb,
            onMissingColumns,
          );
          if (cols) {
            for (const col of cols) {
              options.push({
                label: col.name,
                type: "property",
                detail: `${prefix} · ${col.dataType}${col.primaryKey ? " PK" : ""}`,
                boost: 95,
              });
            }
          }
        }
      }

      if (options.length === 0) return null;
      return { from, options, validFor: /^\w*$/ };
    }

    // 2. Clause-aware unqualified completion
    const word = context.matchBefore(/\w+/);
    if (!word && !context.explicit) return null;
    const from = word ? word.from : context.pos;
    const clause = detectSqlClause(beforeCursor);
    const options: Completion[] = [];
    const seen = new Set<string>();

    const addOption = (opt: Completion) => {
      const k = `${opt.type ?? ""}:${opt.label.toLowerCase()}`;
      if (seen.has(k)) return;
      seen.add(k);
      options.push(opt);
    };

    if (clause === "STATEMENT_START") {
      for (const kw of STATEMENT_START_KEYWORDS) {
        addOption({ label: kw, type: "keyword", boost: 90 });
      }
      return { from, options, validFor: /^\w*$/ };
    }

    if (clause === "EXPECT_TABLE") {
      for (const cte of ctes) {
        addOption({ label: cte.name, type: "class", detail: "CTE", boost: 100 });
      }
      if (schema) {
        if (activeDb && schema.tablesByDatabase[activeDb]) {
          for (const tbl of schema.tablesByDatabase[activeDb]) {
            addOption({ label: tbl, type: "class", detail: `table (${activeDb})`, boost: 95 });
          }
        }
        for (const db of schema.databases) {
          addOption({ label: db, type: "namespace", detail: "database", boost: 88 });
        }
        for (const [db, tables] of Object.entries(schema.tablesByDatabase)) {
          if (db === activeDb) continue;
          for (const tbl of tables) {
            addOption({ label: `${db}.${tbl}`, type: "class", detail: `table (${db})`, boost: 72 });
          }
        }
      }
      return { from, options, validFor: /^\w*$/ };
    }

    if (clause === "AFTER_TABLE") {
      for (const kw of AFTER_TABLE_KEYWORDS) {
        addOption({ label: kw, type: "keyword", boost: 90 });
      }
      return { from, options, validFor: /^\w*$/ };
    }

    if (clause === "AFTER_ORDER_DIR") {
      for (const kw of ["ASC", "DESC", "NULLS FIRST", "NULLS LAST", "LIMIT"]) {
        addOption({ label: kw, type: "keyword", boost: 95 });
      }
      return { from, options, validFor: /^\w*$/ };
    }

    if (clause === "AFTER_LIMIT") {
      for (const val of ["10", "50", "100", "500", "1000", "OFFSET"]) {
        addOption({ label: val, type: val === "OFFSET" ? "keyword" : "constant", boost: 95 });
      }
      return { from, options, validFor: /^\w*$/ };
    }

    if (clause === "AFTER_COLUMN_IN_EXPR") {
      for (const kw of AFTER_COLUMN_KEYWORDS) {
        addOption({ label: kw, type: "keyword", boost: 92 });
      }
      if (schema && refs.length > 0) {
        const seenCols = new Set<string>();
        pushColumnsForRefs(options, seenCols, schema, refs, ctes, activeDb, refs.length > 1, onMissingColumns);
      }
      return { from, options, validFor: /^\w*$/ };
    }

    // Default: EXPECT_COLUMN (SELECT list, WHERE, ON, HAVING, GROUP BY, ORDER BY, SET, etc.)
    if (schema) {
      const seenCols = new Set<string>();
      const multiTable = refs.length > 1;
      pushColumnsForRefs(options, seenCols, schema, refs, ctes, activeDb, multiTable, onMissingColumns);

      // Suggest aliases themselves so typing `c` -> `c.` is effortless
      for (const ref of refs) {
        if (ref.alias) {
          addOption({ label: ref.alias, type: "variable", detail: `alias for ${ref.raw}`, boost: 93 });
        }
      }
    }

    for (const fn of SELECT_FUNCTIONS) {
      addOption({ label: fn, type: "function", detail: "SQL function", boost: 65 });
    }
    for (const kw of EXPR_KEYWORDS) {
      addOption({ label: kw, type: "keyword", boost: 60 });
    }
    if (refs.length === 0) {
      addOption({ label: "FROM", type: "keyword", boost: 75 });
    } else {
      for (const kw of ["FROM", "WHERE", "GROUP BY", "ORDER BY", "HAVING", "LIMIT"]) {
        addOption({ label: kw, type: "keyword", boost: 50 });
      }
    }

    return { from, options, validFor: /^\w*$/ };
  };
}
