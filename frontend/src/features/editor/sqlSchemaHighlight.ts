import { RangeSetBuilder, StateEffect, StateField } from "@codemirror/state";
import { Decoration, EditorView, ViewPlugin, type DecorationSet, type ViewUpdate } from "@codemirror/view";
import type { ConnectionSchemaCache } from "@/lib/api";
import { stripLiteralsAndComments } from "./sqlStatements";

export interface TableRangeMatch {
  from: number;
  to: number;
  database?: string;
  tableName: string;
}

export const setClickableRangeEffect = StateEffect.define<{ from: number; to: number } | null>();
export const refreshSchemaHighlightEffect = StateEffect.define<null>();

const clickableMark = Decoration.mark({ class: "cm-sql-table-clickable" });
const schemaMark = Decoration.mark({ class: "cm-sql-schema" });
const tableMark = Decoration.mark({ class: "cm-sql-table" });
const columnMark = Decoration.mark({ class: "cm-sql-column" });

export const clickableRangeField = StateField.define<DecorationSet>({
  create() {
    return Decoration.none;
  },
  update(value, tr) {
    if (tr.docChanged) {
      value = value.map(tr.changes);
    }
    for (const eff of tr.effects) {
      if (eff.is(setClickableRangeEffect)) {
        if (!eff.value) return Decoration.none;
        const { from, to } = eff.value;
        if (from >= 0 && to > from && to <= tr.newDoc.length) {
          return Decoration.set([clickableMark.range(from, to)]);
        }
        return Decoration.none;
      }
    }
    return value;
  },
  provide: (f) => EditorView.decorations.from(f),
});

const SQL_KEYWORDS = new Set([
  "SELECT", "FROM", "WHERE", "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "OUTER", "CROSS", "ON",
  "AND", "OR", "NOT", "IN", "IS", "NULL", "AS", "ON", "GROUP", "BY", "ORDER", "HAVING", "LIMIT",
  "OFFSET", "UNION", "ALL", "DISTINCT", "INSERT", "INTO", "VALUES", "UPDATE", "SET", "DELETE",
  "CREATE", "ALTER", "DROP", "TABLE", "INDEX", "VIEW", "DATABASE", "SCHEMA", "IF", "EXISTS",
  "CASE", "WHEN", "THEN", "ELSE", "END", "ASC", "DESC", "BETWEEN", "LIKE", "ILIKE", "TRUE", "FALSE",
  "COUNT", "SUM", "AVG", "MIN", "MAX", "COALESCE", "CAST", "WITH", "RECURSIVE", "OVER", "PARTITION",
]);

function cleanIdent(raw: string): string {
  return raw.replace(/^[`"\[]+|[`"\]]+$/g, "").trim();
}

const IDENT_CHAR_RE = /[A-Za-z0-9_$.`"\[\]]/;

/** Resolves a table reference at `pos` (returns its document range + resolved db/table). */
export function findTableRangeAtPos(
  docText: string,
  pos: number,
  database: string | null | undefined,
  schema: ConnectionSchemaCache | null,
): TableRangeMatch | null {
  if (!schema) return null;
  const stripped = stripLiteralsAndComments(docText);
  if (pos < 0 || pos > stripped.length) return null;
  const atPos = stripped[pos] ?? "";
  const beforePos = pos > 0 ? stripped[pos - 1] : "";
  if (!IDENT_CHAR_RE.test(atPos) && !IDENT_CHAR_RE.test(beforePos)) return null;

  let l = pos;
  let r = pos;
  while (l > 0 && IDENT_CHAR_RE.test(stripped[l - 1])) l--;
  while (r < stripped.length && IDENT_CHAR_RE.test(stripped[r])) r++;
  if (l >= r) return null;

  const raw = docText.slice(l, r);
  const parts = raw.split(".").map(cleanIdent).filter(Boolean);
  if (parts.length === 0) return null;

  const currentDb = database ?? "";
  if (parts.length >= 2) {
    const seg0 = parts[0].toLowerCase();
    const seg1 = parts[1].toLowerCase();
    const matchedDb = schema.databases.find((d) => d.toLowerCase() === seg0);
    if (matchedDb) {
      const tbls = schema.tablesByDatabase[matchedDb] ?? [];
      const matchedTbl = tbls.find((t) => t.toLowerCase() === seg1);
      return { from: l, to: r, database: matchedDb, tableName: matchedTbl ?? parts[1] };
    }
    const currentTables = schema.tablesByDatabase[currentDb] ?? [];
    const matchedTbl = currentTables.find((t) => t.toLowerCase() === seg0);
    if (matchedTbl) {
      const dotIdx = raw.indexOf(".");
      return {
        from: l,
        to: dotIdx > 0 ? l + dotIdx : r,
        database: currentDb || undefined,
        tableName: matchedTbl,
      };
    }
    return null;
  }

  const seg0 = parts[0].toLowerCase();
  if (SQL_KEYWORDS.has(parts[0].toUpperCase())) return null;
  const currentTables = schema.tablesByDatabase[currentDb] ?? [];
  const directMatch = currentTables.find((t) => t.toLowerCase() === seg0);
  if (directMatch) {
    return { from: l, to: r, database: currentDb || undefined, tableName: directMatch };
  }
  if (!currentDb) {
    for (const [db, tbls] of Object.entries(schema.tablesByDatabase)) {
      const found = tbls.find((t) => t.toLowerCase() === seg0);
      if (found) return { from: l, to: r, database: db || undefined, tableName: found };
    }
  }
  return null;
}

export function createSqlSchemaHighlightExtension(
  getContext: () => { database?: string | null; schema: ConnectionSchemaCache | null },
) {
  function buildDecorations(view: EditorView): DecorationSet {
    const { database, schema } = getContext();
    if (!schema) return Decoration.none;

    const docText = view.state.doc.toString();
    const stripped = stripLiteralsAndComments(docText);
    const currentDb = database ?? "";

    const dbSet = new Set(schema.databases.map((d) => d.toLowerCase()));
    const tablesByDbLower = new Map<string, Set<string>>();
    const allTablesSet = new Set<string>();
    for (const [db, tbls] of Object.entries(schema.tablesByDatabase)) {
      const s = new Set(tbls.map((t) => t.toLowerCase()));
      tablesByDbLower.set(db.toLowerCase(), s);
      for (const t of s) allTablesSet.add(t);
    }

    const activeTablesSet = currentDb
      ? (tablesByDbLower.get(currentDb.toLowerCase()) ?? new Set<string>())
      : allTablesSet;

    // Collect known columns for active database / cached tables
    const knownColumnsSet = new Set<string>();
    const colsByTableLower = new Map<string, Set<string>>();
    for (const [key, cols] of Object.entries(schema.columnsByTable)) {
      const s = new Set(cols.map((c) => c.name.toLowerCase()));
      colsByTableLower.set(key.toLowerCase(), s);
      if (!currentDb || key.toLowerCase().startsWith(`${currentDb.toLowerCase()}.`)) {
        for (const c of s) knownColumnsSet.add(c);
      }
    }

    const marks: Array<{ from: number; to: number; deco: Decoration }> = [];
    const chainRe = /[A-Za-z0-9_$`"\[\]]+(?:\.[A-Za-z0-9_$`"\[\]]+)*/g;

    for (const range of view.visibleRanges) {
      const slice = stripped.slice(range.from, range.to);
      chainRe.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = chainRe.exec(slice)) !== null) {
        const rawChain = m[0];
        const chainStart = range.from + m.index;
        const segments: Array<{ clean: string; from: number; to: number }> = [];
        let offset = 0;
        for (const part of rawChain.split(".")) {
          const from = chainStart + offset;
          const to = from + part.length;
          const clean = cleanIdent(part);
          if (clean) segments.push({ clean, from, to });
          offset += part.length + 1;
        }
        if (segments.length === 0) continue;

        if (segments.length >= 2) {
          const firstLower = segments[0].clean.toLowerCase();
          const secondLower = segments[1].clean.toLowerCase();
          if (dbSet.has(firstLower)) {
            marks.push({ from: segments[0].from, to: segments[0].to, deco: schemaMark });
            const dbTables = tablesByDbLower.get(firstLower);
            if (dbTables?.has(secondLower)) {
              marks.push({ from: segments[1].from, to: segments[1].to, deco: tableMark });
            }
            if (segments.length >= 3) {
              const thirdLower = segments[2].clean.toLowerCase();
              const tblCols = colsByTableLower.get(`${firstLower}.${secondLower}`);
              if (!tblCols || tblCols.has(thirdLower)) {
                marks.push({ from: segments[2].from, to: segments[2].to, deco: columnMark });
              }
            }
            continue;
          }

          if (activeTablesSet.has(firstLower)) {
            marks.push({ from: segments[0].from, to: segments[0].to, deco: tableMark });
            const tblCols = currentDb ? colsByTableLower.get(`${currentDb.toLowerCase()}.${firstLower}`) : undefined;
            if (!tblCols || tblCols.has(secondLower)) {
              marks.push({ from: segments[1].from, to: segments[1].to, deco: columnMark });
            }
            continue;
          }

          if (knownColumnsSet.has(secondLower)) {
            marks.push({ from: segments[1].from, to: segments[1].to, deco: columnMark });
          }
          continue;
        }

        // Single identifier
        const seg = segments[0];
        if (SQL_KEYWORDS.has(seg.clean.toUpperCase())) continue;
        const lower = seg.clean.toLowerCase();
        if (activeTablesSet.has(lower)) {
          marks.push({ from: seg.from, to: seg.to, deco: tableMark });
        } else if (knownColumnsSet.has(lower)) {
          marks.push({ from: seg.from, to: seg.to, deco: columnMark });
        }
      }
    }

    marks.sort((a, b) => a.from - b.from || a.to - b.to);
    const builder = new RangeSetBuilder<Decoration>();
    let lastTo = -1;
    for (const item of marks) {
      if (item.from >= lastTo && item.to > item.from) {
        builder.add(item.from, item.to, item.deco);
        lastTo = item.to;
      }
    }
    return builder.finish();
  }

  return ViewPlugin.fromClass(
    class {
      decorations: DecorationSet;
      constructor(view: EditorView) {
        this.decorations = buildDecorations(view);
      }
      update(update: ViewUpdate) {
        const shouldRefresh = update.transactions.some((tr) =>
          tr.effects.some((e) => e.is(refreshSchemaHighlightEffect)),
        );
        if (update.docChanged || update.viewportChanged || shouldRefresh) {
          this.decorations = buildDecorations(update.view);
        }
      }
    },
    { decorations: (v) => v.decorations },
  );
}
