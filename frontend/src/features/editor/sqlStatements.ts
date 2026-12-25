import { EditorSelection } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";
import type { SqlLanguage } from "sql-formatter";
import type { DriverKind } from "@/lib/api";

export interface TextRange {
  from: number;
  to: number;
}

/** Finds semicolon-delimited statement ranges while respecting quotes and comments. */
export function splitStatementRanges(text: string): TextRange[] {
  const ranges: TextRange[] = [];
  let start = 0;
  let inSingle = false;
  let inDouble = false;
  let inBacktick = false;
  let inLineComment = false;
  let inBlockComment = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const next = text[i + 1];

    if (inLineComment) {
      if (ch === "\n") inLineComment = false;
      continue;
    }
    if (inBlockComment) {
      if (ch === "*" && next === "/") {
        inBlockComment = false;
        i++;
      }
      continue;
    }
    if (inSingle) {
      if (ch === "'" && next === "'") i++;
      else if (ch === "'") inSingle = false;
      continue;
    }
    if (inDouble) {
      if (ch === '"' && next === '"') i++;
      else if (ch === '"') inDouble = false;
      continue;
    }
    if (inBacktick) {
      if (ch === "`" && next === "`") i++;
      else if (ch === "`") inBacktick = false;
      continue;
    }

    if (ch === "-" && next === "-") {
      inLineComment = true;
      i++;
      continue;
    }
    if (ch === "/" && next === "*") {
      inBlockComment = true;
      i++;
      continue;
    }
    if (ch === "'") {
      inSingle = true;
      continue;
    }
    if (ch === '"') {
      inDouble = true;
      continue;
    }
    if (ch === "`") {
      inBacktick = true;
      continue;
    }
    if (ch === ";") {
      ranges.push({ from: start, to: i + 1 });
      start = i + 1;
    }
  }

  if (start < text.length) {
    ranges.push({ from: start, to: text.length });
  }
  return ranges;
}

export function statementRangeAtCursor(text: string, pos: number): TextRange {
  const ranges = splitStatementRanges(text);
  for (const r of ranges) {
    if (pos >= r.from && pos <= r.to) {
      const slice = text.slice(r.from, r.to);
      const leading = slice.length - slice.trimStart().length;
      const trailing = slice.length - slice.trimEnd().length;
      const from = r.from + leading;
      const to = Math.max(from, r.to - trailing);
      if (text.slice(from, to).trim().length > 0) {
        return { from, to };
      }
    }
  }
  return { from: 0, to: text.length };
}

export function selectCurrentStatement(view: EditorView): boolean {
  const text = view.state.doc.toString();
  const pos = view.state.selection.main.head;
  const range = statementRangeAtCursor(text, pos);
  view.dispatch({
    selection: EditorSelection.range(range.from, range.to),
    scrollIntoView: true,
  });
  return true;
}

/** Smart selection expansion: word -> qualified identifier (db.tbl.col) -> parenthesized group -> SQL statement. */
export function expandSmartSelection(view: EditorView): boolean {
  const text = view.state.doc.toString();
  const sel = view.state.selection.main;
  const from = sel.from;
  const to = sel.to;

  const isWord = (c: string) => /[A-Za-z0-9_$]/.test(c);
  const isQualified = (c: string) => /[A-Za-z0-9_$.`"]/.test(c);

  // 1. Expand to word
  if (from === to) {
    let l = from;
    let r = to;
    while (l > 0 && isWord(text[l - 1])) l--;
    while (r < text.length && isWord(text[r])) r++;
    if (l < r) {
      view.dispatch({ selection: EditorSelection.range(l, r) });
      return true;
    }
  }

  // 2. Expand to qualified identifier (e.g. db.table.column)
  let ql = from;
  let qr = to;
  while (ql > 0 && isQualified(text[ql - 1])) ql--;
  while (qr < text.length && isQualified(text[qr])) qr++;
  if (ql < from || qr > to) {
    view.dispatch({ selection: EditorSelection.range(ql, qr) });
    return true;
  }

  // 3. Expand to enclosing parentheses
  let depth = 0;
  let openIdx = -1;
  for (let i = from - 1; i >= 0; i--) {
    if (text[i] === ")") depth++;
    else if (text[i] === "(") {
      if (depth === 0) {
        openIdx = i;
        break;
      }
      depth--;
    }
  }
  if (openIdx >= 0) {
    depth = 0;
    for (let j = openIdx + 1; j < text.length; j++) {
      if (text[j] === "(") depth++;
      else if (text[j] === ")") {
        if (depth === 0) {
          if (openIdx < from || j + 1 > to) {
            view.dispatch({ selection: EditorSelection.range(openIdx, j + 1) });
            return true;
          }
          break;
        }
        depth--;
      }
    }
  }

  // 4. Expand to full SQL statement
  return selectCurrentStatement(view);
}

const FORMAT_DIALECT: Record<DriverKind, SqlLanguage> = {
  sqlite: "sqlite",
  mariadb: "mariadb",
  mysql: "mysql",
  postgres: "postgresql",
  sqlserver: "tsql",
  clickhouse: "sql",
  redis: "sql",
};

export async function formatSqlClient(sql: string, driver: DriverKind = "sqlite"): Promise<string> {
  if (driver === "redis" || !sql.trim()) return sql;
  try {
    const { format: sqlFormat } = await import("sql-formatter");
    return sqlFormat(sql, {
      language: FORMAT_DIALECT[driver] ?? "sql",
      keywordCase: "upper",
      tabWidth: 2,
    });
  } catch {
    return sql;
  }
}

/**
 * Replaces single-quoted string literals and SQL comments with spaces while keeping indices aligned.
 * Preserves double-quoted ("...") and backtick (`...`) identifiers.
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
    if (ch === "'") {
      out += " ";
      i++;
      while (i < n) {
        if (sql[i] === "\\" && i + 1 < n) {
          out += "  ";
          i += 2;
          continue;
        }
        if (sql[i] === "'") {
          out += " ";
          i++;
          if (sql[i] === "'") {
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

export function classifySqlRiskClient(sql: string, driver: DriverKind = "sqlite"): "read" | "write" | "destructive" {
  const stripped = stripLiteralsAndComments(sql);
  const upper = (driver === "redis" ? stripped.replace(/#.*$/gm, "") : stripped).toUpperCase();
  if (driver === "redis") {
    if (/\b(FLUSHALL|FLUSHDB|DEL|UNLINK|SHUTDOWN|CONFIG|RENAME)\b/.test(upper)) return "destructive";
    if (/\b(SET|MSET|HSET|HDEL|LPUSH|RPUSH|LPOP|RPOP|SADD|SREM|ZADD|ZREM|EXPIRE|INCR|DECR)\b/.test(upper)) return "write";
    return "read";
  }
  if (/\b(DROP|TRUNCATE|ALTER)\b/.test(upper)) return "destructive";
  const stmts = splitStatementRanges(stripped).map((r) => stripped.slice(r.from, r.to).toUpperCase());
  for (const s of stmts) {
    if (/\bDELETE\b/.test(s) && !/\bWHERE\b/.test(s)) return "destructive";
    if (/\bUPDATE\b/.test(s) && !/\bWHERE\b/.test(s)) return "destructive";
  }
  if (/\b(INSERT|UPDATE|DELETE|CREATE|REPLACE)\b/.test(upper)) return "write";
  return "read";
}
