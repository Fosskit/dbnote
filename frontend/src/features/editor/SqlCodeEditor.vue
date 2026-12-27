<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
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
  findNext,
  findPrevious,
  highlightSelectionMatches,
  replaceAll,
  replaceNext,
  search,
  SearchQuery,
  selectMatches,
  selectNextOccurrence,
  selectSelectionMatches,
  setSearchQuery,
} from "@codemirror/search";
import { linter, lintGutter, type Diagnostic } from "@codemirror/lint";
import { sql, MySQL, SQLite, StandardSQL } from "@codemirror/lang-sql";
import { Expand, RefreshCw, Sparkles, WrapText } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import { api, type DriverKind } from "@/lib/api";
import { useTheme } from "@/composables/useTheme";
import { createSqlEditorTheme } from "./sqlTheme";
import { createSqlCompletionSource } from "./sqlCompletion";
import { lintSqlSemantics } from "./sqlSemanticLint";
import { expandSmartSelection, formatSqlClient, selectCurrentStatement, statementRangeAtCursor } from "./sqlStatements";
import { useSchemaCache } from "./useSchemaCache";
import {
  clickableRangeField,
  createSqlSchemaHighlightExtension,
  findTableRangeAtPos,
  refreshSchemaHighlightEffect,
  setClickableRangeEffect,
} from "./sqlSchemaHighlight";
import SqlSearchBar from "./SqlSearchBar.vue";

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
  (e: "openTable", payload: { connectionId: string; database?: string; tableName: string }): void;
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
const searchBarRef = ref<InstanceType<typeof SqlSearchBar> | null>(null);
let view: EditorView | null = null;
const themeCompartment = new Compartment();
const langCompartment = new Compartment();
const ctrlHoverTable = ref(false);
let lastClickableRange: { from: number; to: number } | null = null;

function setClickableHover(next: { from: number; to: number } | null) {
  ctrlHoverTable.value = Boolean(next);
  if (
    lastClickableRange?.from === next?.from &&
    lastClickableRange?.to === next?.to
  ) {
    return;
  }
  lastClickableRange = next;
  view?.dispatch({ effects: setClickableRangeEffect.of(next) });
}

function resolveTableAtPos(docText: string, pos: number) {
  if (!props.connectionId) return null;
  return findTableRangeAtPos(docText, pos, props.database, getCached(props.connectionId));
}

const searchOpen = ref(false);
const showReplace = ref(false);
const searchText = ref("");
const replaceText = ref("");
const caseSensitive = ref(false);
const wholeWord = ref(false);
const regexp = ref(false);
const matchCount = ref(0);
const activeMatchIndex = ref(0);
const regexError = ref(false);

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

async function handleFormat() {
  if (!view) return;
  const sel = view.state.selection.main;
  const fullText = view.state.doc.toString();
  if (sel.from !== sel.to) {
    const formatted = await formatSqlClient(fullText.slice(sel.from, sel.to), props.driver);
    if (!view) return;
    view.dispatch({ changes: { from: sel.from, to: sel.to, insert: formatted } });
  } else {
    const formatted = await formatSqlClient(fullText, props.driver);
    if (!view) return;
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

function buildSearchQuery(): SearchQuery {
  return new SearchQuery({
    search: searchOpen.value ? searchText.value : "",
    replace: replaceText.value,
    caseSensitive: caseSensitive.value,
    wholeWord: wholeWord.value,
    regexp: regexp.value,
  });
}

function updateMatchStats(q?: SearchQuery) {
  if (!view || !searchOpen.value || !searchText.value) {
    matchCount.value = 0;
    activeMatchIndex.value = 0;
    regexError.value = false;
    return;
  }
  const query = q ?? buildSearchQuery();
  if (!query.valid) {
    matchCount.value = 0;
    activeMatchIndex.value = 0;
    regexError.value = regexp.value;
    return;
  }
  regexError.value = false;
  const sel = view.state.selection.main;
  const cursor = query.getCursor(view.state.doc);
  let count = 0;
  let active = 0;
  const MAX_COUNT = 5000;
  let step = cursor.next();
  while (!step.done) {
    count++;
    if (step.value.from === sel.from && step.value.to === sel.to) {
      active = count;
    }
    if (count >= MAX_COUNT) break;
    step = cursor.next();
  }
  matchCount.value = count;
  activeMatchIndex.value = active;
}

function syncSearchQuery() {
  if (!view) return;
  const q = buildSearchQuery();
  view.dispatch({ effects: setSearchQuery.of(q) });
  updateMatchStats(q);
}

function openFind(withReplace = false) {
  if (!view) return;
  const sel = view.state.selection.main;
  if (!sel.empty) {
    const selected = view.state.doc.sliceString(sel.from, sel.to);
    if (!selected.includes("\n")) {
      searchText.value = selected;
    }
  }
  searchOpen.value = true;
  if (withReplace) showReplace.value = true;
  syncSearchQuery();
  void nextTick(() => {
    if (withReplace && searchText.value) {
      searchBarRef.value?.focusReplace();
    } else {
      searchBarRef.value?.focusFind();
    }
  });
}

function closeFind() {
  searchOpen.value = false;
  syncSearchQuery();
  view?.focus();
}

function handleFindNext() {
  if (!view) return;
  findNext(view);
  updateMatchStats();
}

function handleFindPrev() {
  if (!view) return;
  findPrevious(view);
  updateMatchStats();
}

function handleSelectAllMatches() {
  if (!view) return;
  selectMatches(view);
  updateMatchStats();
  view.focus();
}

function handleReplaceNext() {
  if (!view) return;
  replaceNext(view);
  updateMatchStats();
}

function handleReplaceAll() {
  if (!view) return;
  replaceAll(view);
  updateMatchStats();
}

function handleOpenFind() {
  openFind(false);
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
      search(),
      clickableRangeField,
      createSqlSchemaHighlightExtension(() => ({
        database: props.database,
        schema: getCached(props.connectionId),
      })),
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
        {
          key: "Mod-f",
          preventDefault: true,
          run: () => {
            openFind(false);
            return true;
          },
        },
        {
          key: "Mod-h",
          preventDefault: true,
          run: () => {
            openFind(true);
            return true;
          },
        },
        {
          key: "Mod-r",
          preventDefault: true,
          run: () => {
            openFind(true);
            return true;
          },
        },
        {
          key: "F3",
          preventDefault: true,
          run: (v) => findNext(v),
        },
        {
          key: "Mod-g",
          preventDefault: true,
          run: (v) => findNext(v),
        },
        {
          key: "Shift-F3",
          preventDefault: true,
          run: (v) => findPrevious(v),
        },
        {
          key: "Mod-Shift-g",
          preventDefault: true,
          run: (v) => findPrevious(v),
        },
        {
          key: "Escape",
          run: () => {
            if (!searchOpen.value) return false;
            closeFind();
            return true;
          },
        },
        ...closeBracketsKeymap,
        ...defaultKeymap,
        ...historyKeymap,
        ...foldKeymap,
        ...completionKeymap,
      ]),
      EditorView.updateListener.of((update) => {
        if (searchOpen.value && (update.docChanged || update.selectionSet)) {
          updateMatchStats();
        }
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
          setClickableHover(null);
          emit("blur");
        },
        mouseleave: () => {
          setClickableHover(null);
        },
        keyup: (event) => {
          if (!event.ctrlKey && !event.metaKey) {
            setClickableHover(null);
          }
        },
        mousemove: (event, editorView) => {
          if (!(event.ctrlKey || event.metaKey) || !props.connectionId) {
            setClickableHover(null);
            return;
          }
          const pos = editorView.posAtCoords({ x: event.clientX, y: event.clientY });
          if (pos === null) {
            setClickableHover(null);
            return;
          }
          const hit = resolveTableAtPos(editorView.state.doc.toString(), pos);
          setClickableHover(hit ? { from: hit.from, to: hit.to } : null);
        },
        mousedown: (event, editorView) => {
          if (!(event.ctrlKey || event.metaKey) || event.button !== 0 || event.altKey || event.shiftKey || !props.connectionId) {
            return false;
          }
          const pos = editorView.posAtCoords({ x: event.clientX, y: event.clientY });
          if (pos === null) return false;
          const docText = editorView.state.doc.toString();
          const hit = resolveTableAtPos(docText, pos);
          if (hit) {
            event.preventDefault();
            emit("openTable", {
              connectionId: props.connectionId,
              database: hit.database,
              tableName: hit.tableName,
            });
            return true;
          }
          const dbKey = props.database ?? "";
          if (props.database && !getCached(props.connectionId)?.tablesByDatabase[dbKey]) {
            event.preventDefault();
            const cid = props.connectionId;
            void ensureDatabaseTables(cid, props.database).then(() => {
              const resolved = resolveTableAtPos(docText, pos);
              if (resolved) {
                emit("openTable", {
                  connectionId: cid,
                  database: resolved.database,
                  tableName: resolved.tableName,
                });
              }
            });
            return true;
          }
          return false;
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
    view?.dispatch({ effects: refreshSchemaHighlightEffect.of(null) });
  },
);

watch(cachedTableCount, () => {
  view?.dispatch({ effects: refreshSchemaHighlightEffect.of(null) });
});

watch([searchOpen, searchText, replaceText, caseSensitive, wholeWord, regexp], () => {
  syncSearchQuery();
});

onBeforeUnmount(() => {
  view?.destroy();
  view = null;
});

function focusEditor() {
  view?.focus();
}

function onHostClick(e: MouseEvent) {
  const target = e.target as HTMLElement | null;
  if (!target) return;
  if (target === hostRef.value || target.classList.contains("cm-scroller")) {
    view?.focus();
  }
}

const editorMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  tableHit: { connectionId: string; database?: string; tableName: string } | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, tableHit: null, items: [] });

function openEditorMenu(ev: MouseEvent) {
  if (!view) return;
  const sel = view.state.selection.main;
  const hasSel = sel.from !== sel.to;
  const docText = view.state.doc.toString();
  const hasContent = docText.trim().length > 0;
  const clickPos = view.posAtCoords({ x: ev.clientX, y: ev.clientY }) ?? sel.head;
  const hit = resolveTableAtPos(docText, clickPos);
  editorMenu.tableHit = hit && props.connectionId
    ? { connectionId: props.connectionId, database: hit.database, tableName: hit.tableName }
    : null;
  editorMenu.x = ev.clientX;
  editorMenu.y = ev.clientY;

  const items: ContextMenuItem[] = [];
  if (editorMenu.tableHit) {
    items.push(
      { id: "open-table", label: `Open Table "${editorMenu.tableHit.tableName}"`, icon: "table" },
      { id: "div-tbl", label: "", divider: true },
    );
  }
  items.push(
    {
      id: "run-stmt",
      label: hasSel ? "Run Selection" : "Run Current Statement",
      icon: "play",
      shortcut: "Ctrl+Enter",
      disabled: !hasContent,
    },
    { id: "run-all", label: "Run All", icon: "play", disabled: !hasContent },
    { id: "div-fmt", label: "", divider: true },
    { id: "format", label: "Format SQL", icon: "edit", shortcut: "Shift+Alt+F", disabled: !hasContent },
    { id: "toggle-comment", label: "Toggle Comment", icon: "query", shortcut: "Ctrl+/" },
    { id: "select-stmt", label: "Select Current Statement", shortcut: "Ctrl+Shift+L", disabled: !hasContent },
    { id: "expand-sel", label: "Expand Smart Selection", shortcut: "Alt+Up", disabled: !hasContent },
    { id: "dup-line", label: "Duplicate Line", shortcut: "Shift+Alt+Down" },
    { id: "div-edit", label: "", divider: true },
    { id: "cut", label: "Cut", shortcut: "Ctrl+X", disabled: !hasSel },
    { id: "copy", label: "Copy", icon: "copy", shortcut: "Ctrl+C" },
    { id: "copy-stmt", label: "Copy Current Statement", icon: "copy", disabled: !hasContent },
    { id: "paste", label: "Paste", shortcut: "Ctrl+V" },
    { id: "select-all", label: "Select All", shortcut: "Ctrl+A", disabled: !hasContent },
    { id: "div-find", label: "", divider: true },
    { id: "find", label: "Find & Replace...", icon: "search", shortcut: "Ctrl+F" },
  );
  if (props.connectionId && props.driver !== "redis") {
    items.push({ id: "refresh-schema", label: "Refresh Schema Cache", icon: "refresh" });
  }
  editorMenu.items = items;
  editorMenu.open = true;
}

async function onSelectEditorMenu(id: string) {
  if (!view) return;
  const sel = view.state.selection.main;
  const docText = view.state.doc.toString();

  if (id === "open-table" && editorMenu.tableHit) {
    emit("openTable", editorMenu.tableHit);
  } else if (id === "run-stmt") {
    runAtCursorOrSelection();
  } else if (id === "run-all") {
    emit("run", docText);
  } else if (id === "format") {
    await handleFormat();
  } else if (id === "toggle-comment") {
    handleToggleComment();
  } else if (id === "select-stmt") {
    handleSelectStatement();
  } else if (id === "expand-sel") {
    handleSmartExpand();
  } else if (id === "dup-line") {
    handleDuplicateLine();
  } else if (id === "cut" && sel.from !== sel.to) {
    const text = docText.slice(sel.from, sel.to);
    await navigator.clipboard?.writeText(text).catch(() => undefined);
    view.dispatch({ changes: { from: sel.from, to: sel.to, insert: "" } });
    view.focus();
  } else if (id === "copy") {
    if (sel.from !== sel.to) {
      await navigator.clipboard?.writeText(docText.slice(sel.from, sel.to)).catch(() => undefined);
    } else {
      copyLineIfNoSelection(view);
    }
  } else if (id === "copy-stmt") {
    const range = statementRangeAtCursor(docText, sel.head);
    const stmt = docText.slice(range.from, range.to).trim();
    if (stmt) await navigator.clipboard?.writeText(stmt).catch(() => undefined);
  } else if (id === "paste") {
    try {
      const clip = await navigator.clipboard.readText();
      view.dispatch({
        changes: { from: sel.from, to: sel.to, insert: clip },
        selection: EditorSelection.cursor(sel.from + clip.length),
      });
      view.focus();
    } catch {
      // Clipboard read permission denied
    }
  } else if (id === "select-all") {
    view.dispatch({ selection: { anchor: 0, head: docText.length } });
    view.focus();
  } else if (id === "find") {
    openFind(true);
  } else if (id === "refresh-schema") {
    await refreshSchemaCache();
  }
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
    :class="flush ? '' : 'rounded-md border dbn-border'"
  >
    <!-- Compact Editor Intelligence Bar -->
    <div v-if="showToolbar" class="flex items-center justify-between px-2.5 py-1 border-b dbn-border dbn-panel text-[11px] dbn-muted">
      <div class="flex items-center gap-2">
        <span class="font-mono uppercase text-[11px]">{{ driver }}</span>
        <span v-if="database" class="font-mono opacity-80">· {{ database }}</span>
        <button
          v-if="connectionId && driver !== 'redis'"
          type="button"
          class="inline-flex items-center gap-1 px-1.5 py-0.5 rounded hover:opacity-100 text-[11px]"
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

    <SqlSearchBar
      ref="searchBarRef"
      :open="searchOpen"
      :show-replace="showReplace"
      :query="searchText"
      :replace-text="replaceText"
      :case-sensitive="caseSensitive"
      :whole-word="wholeWord"
      :regexp="regexp"
      :match-count="matchCount"
      :active-match-index="activeMatchIndex"
      :regex-error="regexError"
      @update:query="searchText = $event"
      @update:replace-text="replaceText = $event"
      @update:case-sensitive="caseSensitive = $event"
      @update:whole-word="wholeWord = $event"
      @update:regexp="regexp = $event"
      @update:show-replace="showReplace = $event"
      @next="handleFindNext"
      @prev="handleFindPrev"
      @select-all="handleSelectAllMatches"
      @replace="handleReplaceNext"
      @replace-all="handleReplaceAll"
      @close="closeFind"
    />

    <div
      ref="hostRef"
      class="w-full flex-1 overflow-auto"
      :class="ctrlHoverTable ? 'cursor-pointer' : 'cursor-text'"
      :style="{ minHeight }"
      @click="onHostClick"
      @contextmenu.prevent.stop="openEditorMenu($event)"
    />

    <AppContextMenu
      :open="editorMenu.open"
      :x="editorMenu.x"
      :y="editorMenu.y"
      :items="editorMenu.items"
      @close="editorMenu.open = false"
      @select="onSelectEditorMenu"
    />
  </div>
</template>
