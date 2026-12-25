import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { EditorView } from "@codemirror/view";
import { tags as t } from "@lezer/highlight";
import type { ThemeMode } from "@/composables/useTheme";

export function createSqlEditorTheme(mode: ThemeMode) {
  const isDark = mode === "dark";

  const baseTheme = EditorView.theme(
    {
      "&": {
        backgroundColor: "var(--dbn-input)",
        color: "var(--dbn-text)",
        fontSize: "12px",
        fontFamily: "var(--dbn-font-mono)",
        minHeight: "inherit",
        height: "100%",
      },
      ".cm-scroller": {
        minHeight: "inherit",
        height: "100%",
        overflow: "auto",
      },
      ".cm-content": {
        caretColor: "var(--dbn-accent)",
        padding: "8px 0",
        minHeight: "100%",
        cursor: "text",
      },
      ".cm-cursor, .cm-dropCursor": {
        borderLeftColor: "var(--dbn-accent)",
      },
      "&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection": {
        backgroundColor: "var(--dbn-accent-soft)",
      },
      ".cm-activeLine": {
        backgroundColor: isDark ? "rgb(255 255 255 / 0.03)" : "rgb(0 0 0 / 0.03)",
      },
      ".cm-gutters": {
        backgroundColor: "var(--dbn-panel)",
        color: "var(--dbn-muted)",
        borderRight: "1px solid var(--dbn-border)",
      },
      ".cm-activeLineGutter": {
        backgroundColor: "var(--dbn-elevated)",
        color: "var(--dbn-text)",
      },
      ".cm-tooltip": {
        backgroundColor: "var(--dbn-elevated)",
        color: "var(--dbn-text)",
        border: "1px solid var(--dbn-border)",
        borderRadius: "6px",
        boxShadow: "0 10px 25px rgb(0 0 0 / 0.35)",
      },
      ".cm-tooltip-autocomplete > ul > li[aria-selected]": {
        backgroundColor: "var(--dbn-accent-soft)",
        color: "var(--dbn-text)",
      },
      ".cm-completionLabel": {
        fontFamily: "var(--dbn-font-mono)",
        fontSize: "12px",
      },
      ".cm-completionDetail": {
        color: "var(--dbn-muted)",
        fontSize: "11px",
        marginLeft: "8px",
      },
      ".cm-diagnostic-error": {
        borderLeft: "3px solid #f43f5e",
      },
      ".cm-searchMatch": {
        backgroundColor: isDark ? "rgb(245 158 11 / 0.24)" : "rgb(245 158 11 / 0.30)",
        borderRadius: "2px",
      },
      ".cm-searchMatch.cm-searchMatch-selected": {
        backgroundColor: "var(--dbn-accent-soft)",
        outline: "1px solid var(--dbn-accent)",
        borderRadius: "2px",
      },
    },
    { dark: isDark },
  );

  const highlightStyle = HighlightStyle.define([
    { tag: [t.keyword, t.operatorKeyword], color: isDark ? "#818cf8" : "#4f46e5", fontWeight: "600" },
    { tag: [t.function(t.variableName), t.standard(t.name)], color: isDark ? "#38bdf8" : "#0284c7" },
    { tag: [t.string, t.special(t.string)], color: isDark ? "#34d399" : "#059669" },
    { tag: [t.number, t.bool, t.null], color: isDark ? "#fbbf24" : "#d97706" },
    { tag: [t.comment, t.lineComment, t.blockComment], color: isDark ? "#64748b" : "#64748b", fontStyle: "italic" },
    { tag: [t.operator, t.punctuation], color: isDark ? "#94a3b8" : "#475569" },
    { tag: [t.typeName, t.propertyName], color: isDark ? "#c084fc" : "#7c3aed" },
  ]);

  return [baseTheme, syntaxHighlighting(highlightStyle)];
}
