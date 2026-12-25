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
      ".cm-matchingBracket": {
        backgroundColor: "var(--dbn-accent-soft)",
        outline: "1px solid var(--dbn-accent)",
        borderRadius: "2px",
      },
      ".cm-sql-schema": {
        color: isDark ? "#c084fc" : "#7c3aed",
        fontWeight: "500",
      },
      ".cm-sql-table": {
        color: isDark ? "#2dd4bf" : "#0f766e",
        fontWeight: "500",
      },
      ".cm-sql-column": {
        color: isDark ? "#7dd3fc" : "#0369a1",
      },
      ".cm-sql-table-clickable": {
        textDecoration: "underline",
        textUnderlineOffset: "3px",
        textDecorationThickness: "1.5px",
        backgroundColor: "var(--dbn-accent-soft)",
        borderRadius: "3px",
        cursor: "pointer",
      },
    },
    { dark: isDark },
  );

  const highlightStyle = HighlightStyle.define([
    {
      tag: [t.keyword, t.controlKeyword, t.definitionKeyword, t.operatorKeyword, t.modifier],
      color: isDark ? "#a78bfa" : "#6d28d9",
      fontWeight: "600",
    },
    { tag: [t.function(t.variableName), t.standard(t.name)], color: isDark ? "#38bdf8" : "#0284c7" },
    { tag: [t.typeName, t.className], color: isDark ? "#f472b6" : "#be185d" },
    { tag: [t.string, t.special(t.string)], color: isDark ? "#34d399" : "#059669" },
    { tag: [t.number, t.integer, t.float, t.bool, t.null], color: isDark ? "#fbbf24" : "#b45309" },
    { tag: [t.special(t.variableName)], color: isDark ? "#fb923c" : "#c2410c" },
    { tag: [t.comment, t.lineComment, t.blockComment], color: "#64748b", fontStyle: "italic" },
    { tag: [t.operator, t.punctuation, t.separator], color: isDark ? "#94a3b8" : "#475569" },
    { tag: [t.bracket, t.paren, t.squareBracket], color: isDark ? "#cbd5e1" : "#334155" },
    { tag: [t.propertyName], color: isDark ? "#7dd3fc" : "#0369a1" },
  ]);

  return [baseTheme, syntaxHighlighting(highlightStyle)];
}
