<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { EditorState, EditorSelection, Compartment } from "@codemirror/state";
import {
  EditorView,
  crosshairCursor,
  drawSelection,
  highlightActiveLine,
  highlightActiveLineGutter,
  keymap,
  lineNumbers,
  rectangularSelection,
} from "@codemirror/view";
import { copyLineDown, defaultKeymap, history, historyKeymap, toggleComment } from "@codemirror/commands";
import { autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap, startCompletion } from "@codemirror/autocomplete";
import { bracketMatching, foldGutter, foldKeymap } from "@codemirror/language";
import {
  highlightSelectionMatches,
  openSearchPanel,
  searchKeymap,
  selectNextOccurrence,
  selectSelectionMatches,
} from "@codemirror/search";
import { linter, lintGutter, type Diagnostic } from "@codemirror/lint";
import { sql, MySQL, SQLite, StandardSQL } from "@codemirror/lang-sql";
import { Expand, RefreshCw, Sparkles, WrapText } from "lucide-vue-next";
import { api, type DriverKind } from "@/lib/api";
import { useTheme } from "@/composables/useTheme";
import { createSqlEditorTheme } from "./sqlTheme";
import { createSqlCompletionSource } from "./sqlCompletion";
import { lintSqlSemantics } from "./sqlSemanticLint";
import { expandSmartSelection, formatSqlClient, selectCurrentStatement, statementRangeAtCursor } from "./sqlStatements";
import { useSchemaCache } from "./useSchemaCache";

const props = withDefaults(
  defineProps<{
    modelValue: string;
    connectionId?: string | null;
    database?: string | null;
    driver?: DriverKind;
    minHeight?: string;
    compact?: boolean;
    showToolbar?: boolean;
    flush?: boolean;
  }>(),
  {
    driver: "sqlite",
    minHeight: "150px",
    compact: false,
    showToolbar: true,
    flush: false,
  },
);

const emit = defineEmits<{
  (e: "update:modelValue", value: string): void;
  (e: "run", sqlToRun: string): void;
  (e: "blur"): void;
}>();

const { themeMode } = useTheme();
const { getCached, ensureSchema, ensureDatabaseTables, ensureTableColumns } = useSchemaCache();
const refreshingSchema = ref(false);

const cachedTableCount = computed(() => {
  const schema = getCached(props.connectionId);
  if (!schema) return 0;
  return Object.values(schema.tablesByDatabase).reduce((sum, list) => sum + list.length, 0);
});

async function refreshSchemaCache() {
  if (!props.connectionId || refreshingSchema.value) return;
  refreshingSchema.value = true;
  try {
    await ensureSchema(props.connectionId, props.database, true);
  } finally {
    refreshingSchema.value = false;
  }
}

const hostRef = ref<HTMLElement | null>(null);
let view: EditorView | null = null;
const themeCompartment = new Compartment();
const langCompartment = new Compartment();

function dialectFor(driver: DriverKind) {
  if (driver === "mariadb" || driver === "mysql") return MySQL;
  if (driver === "sqlite") return SQLite;
  return StandardSQL;
}

function buildSqlExtension() {
  return sql({
    dialect: dialectFor(props.driver),
    upperCaseKeywords: true,
  });
}

function runAtCursorOrSelection(): boolean {
  if (!view) return false;
  const sel = view.state.selection.main;
  const docText = view.state.doc.toString();
  if (sel.from !== sel.to) {
    emit("run", docText.slice(sel.from, sel.to));
    return true;
  }
  const range = statementRangeAtCursor(docText, sel.head);
  emit("run", docText.slice(range.from, range.to));
  return true;
}

function handleFormat() {
  if (!view) return;
  const sel = view.state.selection.main;
  const fullText = view.state.doc.toString();
  if (sel.from !== sel.to) {
    const formatted = formatSqlClient(fullText.slice(sel.from, sel.to), props.driver);
    view.dispatch({ changes: { from: sel.from, to: sel.to, insert: formatted } });
  } else {
    const formatted = formatSqlClient(fullText, props.driver);
    view.dispatch({ changes: { from: 0, to: fullText.length, insert: formatted } });
  }
}

function handleSmartExpand() {
  if (view) expandSmartSelection(view);
}

function handleSelectStatement() {
  if (view) selectCurrentStatement(view);
}

function copyLineIfNoSelection(editorView: EditorView): boolean {
  const sel = editorView.state.selection.main;
  if (!sel.empty) return false;
  const line = editorView.state.doc.lineAt(sel.head);
  void navigator.clipboard?.writeText(`${line.text}\n`).catch(() => undefined);
  return true;
}

function handleDuplicateLine() {
  if (view) copyLineDown(view);
}

function handleToggleComment() {
  if (view) toggleComment(view);
}

function handleOpenFind() {
  if (view) openSearchPanel(view);
}

function addCursorVertical(editorView: EditorView, dir: -1 | 1): boolean {
  const ranges = editorView.state.selection.ranges;
  const newRanges = [...ranges];
  for (const r of ranges) {
    const line = editorView.state.doc.lineAt(r.head);
    const col = r.head - line.from;
    const targetLineNum = line.number + dir;
    if (targetLineNum >= 1 && targetLineNum <= editorView.state.doc.lines) {
      const targetLine = editorView.state.doc.line(targetLineNum);
      const pos = Math.min(targetLine.to, targetLine.from + col);
      newRanges.push(EditorSelection.cursor(pos));
    }
  }
  editorView.dispatch({ selection: EditorSelection.create(newRanges, newRanges.length - 1) });
  return true;
}

const sqlLinter = linter(
  async (editorView): Promise<Diagnostic[]> => {
    if (props.driver === "redis") return [];
    const text = editorView.state.doc.toString();
    if (!text.trim()) return [];

    const semanticDiagnostics = lintSqlSemantics(
      text,
      getCached(props.connectionId),
      props.database || undefined,
      (db, table) => {
        void ensureTableColumns(props.connectionId, db, table);
      },
      (db) => {
        void ensureDatabaseTables(props.connectionId, db);
      },
    );

    try {
      const items = await api.lintSql(text, props.driver);
      const diagnostics: Diagnostic[] = [...semanticDiagnostics];
      for (const item of items) {
        const lineInfo = editorView.state.doc.line(Math.min(item.line, editorView.state.doc.lines));
        const from = Math.min(lineInfo.to, lineInfo.from + Math.max(0, item.column - 1));
        const to = Math.min(lineInfo.to, Math.max(from + 1, lineInfo.from + item.endColumn - 1));
        diagnostics.push({
          from,
          to,
          severity: item.severity,
          message: item.message,
        });
      }
      return diagnostics;
    } catch {
      return semanticDiagnostics;
    }
  },
  { delay: 300 },
);

onMounted(() => {
  if (!hostRef.value) return;
  void ensureSchema(props.connectionId, props.database);

  const completionSource = createSqlCompletionSource(
    () => getCached(props.connectionId),
    () => props.database || undefined,
    (db, table) => {
      void ensureTableColumns(props.connectionId, db, table).then((loaded) => {
        if (loaded && view && view.hasFocus) {
          startCompletion(view);
        }
      });
    },
    (db) => {
      void ensureDatabaseTables(props.connectionId, db).then((loaded) => {
        if (loaded && view && view.hasFocus) {
          startCompletion(view);
        }
      });
    },
  );

  const state = EditorState.create({
    doc: props.modelValue ?? "",
    extensions: [
      EditorState.allowMultipleSelections.of(true),
      drawSelection(),
      rectangularSelection(),
      crosshairCursor(),
      EditorView.clickAddsSelectionRange.of((e) => e.altKey),
      lineNumbers(),
      highlightActiveLineGutter(),
      highlightActiveLine(),
      history(),
      foldGutter(),
      bracketMatching(),
      closeBrackets(),
      highlightSelectionMatches(),
      lintGutter(),
      sqlLinter,
      langCompartment.of(buildSqlExtension()),
      autocompletion({ override: [completionSource], activateOnTyping: true }),
      themeCompartment.of(createSqlEditorTheme(themeMode.value)),
      keymap.of([
        {
          key: "Mod-Enter",
          run: () => runAtCursorOrSelection(),
        },
        {
          key: "Shift-Alt-f",
          run: () => {
            handleFormat();
            return true;
          },
        },
        {
          key: "Alt-ArrowUp",
          run: (v) => expandSmartSelection(v),
        },
        {
          key: "Mod-c",
          run: (v) => copyLineIfNoSelection(v),
        },
        {
          key: "Mod-d",
          preventDefault: true,
          run: (v) => copyLineDown(v),
        },
        {
          key: "Mod-/",
          preventDefault: true,
          run: (v) => toggleComment(v),
        },
        {
          key: "Mod-Shift-d",
          preventDefault: true,
          run: selectNextOccurrence,
        },
        {
          key: "Alt-j",
          preventDefault: true,
          run: selectNextOccurrence,
        },
        {
          key: "Mod-Alt-d",
          preventDefault: true,
          run: selectSelectionMatches,
        },
        {
          key: "Mod-Alt-ArrowUp",
          preventDefault: true,
          run: (v) => addCursorVertical(v, -1),
        },
        {
          key: "Mod-Alt-ArrowDown",
          preventDefault: true,
          run: (v) => addCursorVertical(v, 1),
        },
        {
          key: "Mod-Shift-l",
          run: (v) => selectCurrentStatement(v),
        },
        ...closeBracketsKeymap,
        ...defaultKeymap,
        ...searchKeymap,
        ...historyKeymap,
        ...foldKeymap,
        ...completionKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) {
          emit("update:modelValue", update.state.doc.toString());
          const insertedDot = update.transactions.some(
            (tr) => tr.isUserEvent("input.type") && tr.changes.iterChanges((_fA, _tA, _fB, _tB, inserted) => {
              if (inserted.toString() === ".") {
                queueMicrotask(() => startCompletion(update.view));
              }
            }),
          );
          void insertedDot;
        }
      }),
      EditorView.domEventHandlers({
        blur: () => {
          emit("blur");
        },
      }),
    ],
  });

  view = new EditorView({
    state,
    parent: hostRef.value,
  });
});

watch(
  () => props.modelValue,
  (next) => {
    if (!view) return;
    const current = view.state.doc.toString();
    if (next !== current) {
      view.dispatch({ changes: { from: 0, to: current.length, insert: next ?? "" } });
    }
  },
);

watch(themeMode, (mode) => {
  if (!view) return;
  view.dispatch({ effects: themeCompartment.reconfigure(createSqlEditorTheme(mode)) });
});

watch(
  () => props.driver,
  () => {
    if (!view) return;
    view.dispatch({ effects: langCompartment.reconfigure(buildSqlExtension()) });
  },
);

watch(
  () => [props.connectionId, props.database],
  ([cid, db]) => {
    void ensureSchema(cid, db);
  },
);

onBeforeUnmount(() => {
  view?.destroy();
  view = null;
});

function focusEditor() {
  view?.focus();
}

defineExpose({
  format: handleFormat,
  runAtCursor: runAtCursorOrSelection,
  focus: focusEditor,
  expandSelection: handleSmartExpand,
  selectStatement: handleSelectStatement,
  duplicateLine: handleDuplicateLine,
  toggleComment: handleToggleComment,
  openFind: handleOpenFind,
  refreshSchema: refreshSchemaCache,
  cachedTableCount,
  refreshingSchema,
});
</script>

<template>
  <div
    class="flex flex-col overflow-hidden dbn-input"
    :class="flush ? 'border-b dbn-border' : 'rounded-md border dbn-border'"
  >
    <!-- Compact Editor Intelligence Bar -->
    <div v-if="showToolbar" class="flex items-center justify-between px-2.5 py-1 border-b dbn-border dbn-panel text-[11px] dbn-muted">
      <div class="flex items-center gap-2">
        <span class="font-mono uppercase text-[10px]">{{ driver }}</span>
        <span v-if="database" class="font-mono opacity-80">· {{ database }}</span>
        <button
          v-if="connectionId && driver !== 'redis'"
          type="button"
          class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded hover:opacity-100 text-[10px]"
          title="Refresh cached databases, tables & columns for autocomplete"
          @click="refreshSchemaCache"
        >
          <RefreshCw class="w-2.5 h-2.5" :class="{ 'animate-spin': refreshingSchema }" />
          <span>{{ cachedTableCount > 0 ? `${cachedTableCount} tables` : "Load schema" }}</span>
        </button>
      </div>
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:opacity-100 inline-flex items-center gap-1"
          title="Expand Smart Selection (Alt+Up)"
          @click="handleSmartExpand"
        >
          <Expand class="w-3 h-3" />
          <span v-if="!compact">Expand</span>
        </button>
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:opacity-100 inline-flex items-center gap-1"
          title="Select Statement (Ctrl+Shift+L)"
          @click="handleSelectStatement"
        >
          <WrapText class="w-3 h-3" />
          <span v-if="!compact">Stmt</span>
        </button>
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:opacity-100 inline-flex items-center gap-1"
          title="Format SQL (Shift+Alt+F)"
          @click="handleFormat"
        >
          <Sparkles class="w-3 h-3" />
          <span v-if="!compact">Format</span>
        </button>
      </div>
    </div>

    <div
      ref="hostRef"
      class="w-full flex-1 overflow-auto cursor-text"
      :style="{ minHeight }"
      @click.self="focusEditor"
    />
  </div>
</template>
