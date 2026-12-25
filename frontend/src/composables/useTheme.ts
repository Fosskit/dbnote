import { ref, watch } from "vue";

export type ThemeMode = "dark" | "light";
export type GrayScaleId = "neutral" | "zinc" | "slate" | "stone";
export type AccentColorId = "indigo" | "blue" | "emerald" | "amber" | "rose" | "violet";
export type IconThemeId = "lucide" | "mdi" | "heroicons" | "fa6-solid" | "solar";
export type RadiusPresetId = "sharp" | "subtle" | "rounded" | "soft";

export const RADIUS_PRESETS: Array<{
  id: RadiusPresetId;
  label: string;
  panel: string;
  control: string;
  input: string;
}> = [
  { id: "sharp", label: "Sharp", panel: "2px", control: "2px", input: "2px" },
  { id: "subtle", label: "Subtle", panel: "6px", control: "4px", input: "4px" },
  { id: "rounded", label: "Rounded", panel: "10px", control: "6px", input: "6px" },
  { id: "soft", label: "Soft", panel: "14px", control: "10px", input: "8px" },
];

export const KHMER_FONT_OPTIONS: Array<{ value: string; label: string }> = [
  { value: '"Khmer OS Content"', label: "Khmer OS Content" },
  { value: '"Khmer OS Siemreap"', label: "Khmer OS Siemreap" },
  { value: '"Khmer OS Battambang"', label: "Khmer OS Battambang" },
  { value: '"Khmer OS System"', label: "Khmer OS System" },
  { value: '"Noto Sans Khmer"', label: "Noto Sans Khmer" },
  { value: '"Kantumruy Pro"', label: "Kantumruy Pro" },
];

export const GENERAL_FONT_OPTIONS: Array<{ value: string; label: string }> = [
  { value: '"Segoe UI", Inter, system-ui', label: "System Default (Segoe UI / Inter)" },
  { value: 'Inter, "Segoe UI"', label: "Inter" },
  { value: '"Segoe UI"', label: "Segoe UI" },
  { value: 'Roboto, "Segoe UI"', label: "Roboto" },
  { value: '"Noto Sans", "Segoe UI"', label: "Noto Sans" },
];

export const CONSOLE_FONT_OPTIONS: Array<{ value: string; label: string }> = [
  { value: '"JetBrains Mono"', label: "JetBrains Mono" },
  { value: 'Consolas', label: "Consolas" },
  { value: '"Cascadia Mono"', label: "Cascadia Mono" },
  { value: '"Cascadia Code"', label: "Cascadia Code" },
  { value: '"Fira Code"', label: "Fira Code" },
  { value: '"Source Code Pro"', label: "Source Code Pro" },
  { value: 'ui-monospace, SFMono-Regular, Menlo, Monaco', label: "System Monospace" },
];

export const GRAY_SCALES: Array<{ id: GrayScaleId; label: string; darkPreview: string; lightPreview: string }> = [
  { id: "neutral", label: "Neutral", darkPreview: "#171717", lightPreview: "#f5f5f5" },
  { id: "zinc", label: "Zinc", darkPreview: "#18181b", lightPreview: "#f4f4f5" },
  { id: "slate", label: "Slate", darkPreview: "#0f172a", lightPreview: "#f1f5f9" },
  { id: "stone", label: "Stone", darkPreview: "#1c1917", lightPreview: "#f5f5f4" },
];

export const ACCENT_COLORS: Array<{
  id: AccentColorId;
  label: string;
  hex: string;
  hoverHex: string;
  softHex: string;
}> = [
  { id: "indigo", label: "Indigo", hex: "#4f46e5", hoverHex: "#6366f1", softHex: "rgb(79 70 229 / 0.18)" },
  { id: "blue", label: "Blue", hex: "#2563eb", hoverHex: "#3b82f6", softHex: "rgb(37 99 235 / 0.18)" },
  { id: "emerald", label: "Emerald", hex: "#059669", hoverHex: "#10b981", softHex: "rgb(5 150 105 / 0.18)" },
  { id: "amber", label: "Amber", hex: "#d97706", hoverHex: "#f59e0b", softHex: "rgb(217 119 6 / 0.18)" },
  { id: "rose", label: "Rose", hex: "#e11d48", hoverHex: "#f43f5e", softHex: "rgb(225 29 72 / 0.18)" },
  { id: "violet", label: "Violet", hex: "#7c3aed", hoverHex: "#8b5cf6", softHex: "rgb(124 58 237 / 0.18)" },
];

export const ICON_THEMES: Array<{ id: IconThemeId; label: string; description: string }> = [
  { id: "lucide", label: "Lucide", description: "Clean open-source stroke icons" },
  { id: "mdi", label: "Material Design", description: "Google Material Design Icons" },
  { id: "heroicons", label: "Heroicons", description: "Tailwind UI icon set" },
  { id: "fa6-solid", label: "FontAwesome 6", description: "Classic solid icon family" },
  { id: "solar", label: "Solar", description: "Rounded bold-duotone icon set" },
];

const GRAY_PALETTES: Record<
  GrayScaleId,
  Record<
    ThemeMode,
    {
      canvas: string;
      rail: string;
      panel: string;
      elevated: string;
      input: string;
      border: string;
      text: string;
      muted: string;
      scroll: string;
    }
  >
> = {
  neutral: {
    dark: {
      canvas: "#0e0e0e",
      rail: "#141414",
      panel: "#141414",
      elevated: "#1e1e1e",
      input: "#111111",
      border: "rgb(38 38 38)",
      text: "#fafafa",
      muted: "#a3a3a3",
      scroll: "rgb(64 64 64 / 0.85)",
    },
    light: {
      canvas: "#eaeaea",
      rail: "#f5f5f5",
      panel: "#f5f5f5",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(208 208 208)",
      text: "#171717",
      muted: "#525252",
      scroll: "rgb(148 148 148 / 0.85)",
    },
  },
  zinc: {
    dark: {
      canvas: "#0e0e11",
      rail: "#141418",
      panel: "#141418",
      elevated: "#1d1d22",
      input: "#101013",
      border: "rgb(39 39 42)",
      text: "#fafafa",
      muted: "#a1a1aa",
      scroll: "rgb(63 63 70 / 0.85)",
    },
    light: {
      canvas: "#ececef",
      rail: "#f6f6f8",
      panel: "#f6f6f8",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(210 210 216)",
      text: "#18181b",
      muted: "#52525b",
      scroll: "rgb(148 148 158 / 0.85)",
    },
  },
  slate: {
    dark: {
      canvas: "#0c1220",
      rail: "#121a2b",
      panel: "#121a2b",
      elevated: "#192338",
      input: "#0d1322",
      border: "rgb(30 41 59 / 0.9)",
      text: "#f1f5f9",
      muted: "#94a3b8",
      scroll: "rgb(51 65 85 / 0.85)",
    },
    light: {
      canvas: "#e6ecf4",
      rail: "#f4f7fb",
      panel: "#f4f7fb",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(203 213 225)",
      text: "#0f172a",
      muted: "#475569",
      scroll: "rgb(140 156 175 / 0.85)",
    },
  },
  stone: {
    dark: {
      canvas: "#110f0d",
      rail: "#181513",
      panel: "#181513",
      elevated: "#221e1b",
      input: "#13100f",
      border: "rgb(41 37 36)",
      text: "#fafaf9",
      muted: "#a8a29e",
      scroll: "rgb(68 64 60 / 0.85)",
    },
    light: {
      canvas: "#ece9e6",
      rail: "#f6f4f2",
      panel: "#f6f4f2",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(214 211 209)",
      text: "#1c1917",
      muted: "#57534e",
      scroll: "rgb(156 150 144 / 0.85)",
    },
  },
};

const MODE_KEY = "dbnote.themeMode";
const GRAY_KEY = "dbnote.grayScale";
const ACCENT_KEY = "dbnote.accentColor";
const ICON_KEY = "dbnote.iconTheme";
const RADIUS_KEY = "dbnote.radiusPreset";
const KHMER_FONT_KEY = "dbnote.khmerFont";
const GENERAL_FONT_KEY = "dbnote.generalFont";
const CONSOLE_FONT_KEY = "dbnote.consoleFont";

const themeMode = ref<ThemeMode>((localStorage.getItem(MODE_KEY) as ThemeMode) || "dark");
const grayScale = ref<GrayScaleId>((localStorage.getItem(GRAY_KEY) as GrayScaleId) || "zinc");
const accentColor = ref<AccentColorId>((localStorage.getItem(ACCENT_KEY) as AccentColorId) || "indigo");
const iconTheme = ref<IconThemeId>((localStorage.getItem(ICON_KEY) as IconThemeId) || "lucide");
const radiusPreset = ref<RadiusPresetId>((localStorage.getItem(RADIUS_KEY) as RadiusPresetId) || "rounded");
const khmerFont = ref<string>(localStorage.getItem(KHMER_FONT_KEY) || KHMER_FONT_OPTIONS[0].value);
const generalFont = ref<string>(localStorage.getItem(GENERAL_FONT_KEY) || GENERAL_FONT_OPTIONS[0].value);
const consoleFont = ref<string>(localStorage.getItem(CONSOLE_FONT_KEY) || CONSOLE_FONT_OPTIONS[0].value);

const loadedFontKeys = new Set<string>();

function loadSelectedFonts() {
  const selections = `${generalFont.value} ${khmerFont.value} ${consoleFont.value}`;
  const loadOnce = (key: string, loader: () => Promise<unknown>) => {
    if (loadedFontKeys.has(key)) return;
    loadedFontKeys.add(key);
    void loader().catch(() => undefined);
  };

  if (selections.includes("Roboto")) {
    loadOnce("roboto", () => Promise.all([import("@fontsource/roboto/400.css"), import("@fontsource/roboto/500.css")]));
  }
  if (selections.includes('"Noto Sans"')) {
    loadOnce("noto-sans", () => Promise.all([import("@fontsource/noto-sans/400.css"), import("@fontsource/noto-sans/600.css")]));
  }
  if (selections.includes("Noto Sans Khmer")) {
    loadOnce("noto-sans-khmer", () =>
      Promise.all([import("@fontsource/noto-sans-khmer/400.css"), import("@fontsource/noto-sans-khmer/600.css")]),
    );
  }
  if (selections.includes("Kantumruy Pro")) {
    loadOnce("kantumruy-pro", () =>
      Promise.all([import("@fontsource/kantumruy-pro/400.css"), import("@fontsource/kantumruy-pro/600.css")]),
    );
  }
  if (selections.includes("Fira Code")) {
    loadOnce("fira-code", () => import("@fontsource/fira-code/400.css"));
  }
  if (selections.includes("Source Code Pro")) {
    loadOnce("source-code-pro", () => import("@fontsource/source-code-pro/400.css"));
  }
}

function applyTheme() {
  loadSelectedFonts();
  const root = document.documentElement;
  const palette = GRAY_PALETTES[grayScale.value]?.[themeMode.value] ?? GRAY_PALETTES.zinc.dark;
  const accent = ACCENT_COLORS.find((a) => a.id === accentColor.value) ?? ACCENT_COLORS[0];

  root.setAttribute("data-theme-mode", themeMode.value);
  root.style.setProperty("--dbn-canvas", palette.canvas);
  root.style.setProperty("--dbn-rail", palette.rail);
  root.style.setProperty("--dbn-panel", palette.panel);
  root.style.setProperty("--dbn-elevated", palette.elevated);
  root.style.setProperty("--dbn-input", palette.input);
  root.style.setProperty("--dbn-border", palette.border);
  root.style.setProperty("--dbn-text", palette.text);
  root.style.setProperty("--dbn-muted", palette.muted);
  root.style.setProperty("--dbn-scroll", palette.scroll);
  root.style.setProperty("--dbn-accent", accent.hex);
  root.style.setProperty("--dbn-accent-hover", accent.hoverHex);
  root.style.setProperty("--dbn-accent-soft", accent.softHex);
  const rad = RADIUS_PRESETS.find((r) => r.id === radiusPreset.value) ?? RADIUS_PRESETS[2];
  root.style.setProperty("--dbn-radius-panel", rad.panel);
  root.style.setProperty("--dbn-radius-control", rad.control);
  root.style.setProperty("--dbn-radius-input", rad.input);
  root.style.setProperty("--dbn-font-khmer", khmerFont.value);
  root.style.setProperty("--dbn-font-sans", `${generalFont.value}, ${khmerFont.value}, system-ui, sans-serif`);
  root.style.setProperty("--dbn-font-mono", `${consoleFont.value}, ${khmerFont.value}, ui-monospace, Consolas, monospace`);
}

applyTheme();

watch([themeMode, grayScale, accentColor, radiusPreset, khmerFont, generalFont, consoleFont], () => {
  localStorage.setItem(MODE_KEY, themeMode.value);
  localStorage.setItem(GRAY_KEY, grayScale.value);
  localStorage.setItem(ACCENT_KEY, accentColor.value);
  localStorage.setItem(RADIUS_KEY, radiusPreset.value);
  localStorage.setItem(KHMER_FONT_KEY, khmerFont.value);
  localStorage.setItem(GENERAL_FONT_KEY, generalFont.value);
  localStorage.setItem(CONSOLE_FONT_KEY, consoleFont.value);
  applyTheme();
});

watch(iconTheme, (next) => {
  localStorage.setItem(ICON_KEY, next);
});

export function exportThemeState(): Record<string, unknown> {
  return {
    themeMode: themeMode.value,
    grayScale: grayScale.value,
    accentColor: accentColor.value,
    iconTheme: iconTheme.value,
    radiusPreset: radiusPreset.value,
    khmerFont: khmerFont.value,
    generalFont: generalFont.value,
    consoleFont: consoleFont.value,
  };
}

export function hydrateThemeState(saved?: Record<string, unknown> | null): void {
  if (!saved || typeof saved !== "object") return;
  if (saved.themeMode === "dark" || saved.themeMode === "light") themeMode.value = saved.themeMode;
  if (typeof saved.grayScale === "string") grayScale.value = saved.grayScale as GrayScaleId;
  if (typeof saved.accentColor === "string") accentColor.value = saved.accentColor as AccentColorId;
  if (typeof saved.iconTheme === "string") iconTheme.value = saved.iconTheme as IconThemeId;
  if (typeof saved.radiusPreset === "string") radiusPreset.value = saved.radiusPreset as RadiusPresetId;
  if (typeof saved.khmerFont === "string") khmerFont.value = saved.khmerFont;
  if (typeof saved.generalFont === "string") generalFont.value = saved.generalFont;
  if (typeof saved.consoleFont === "string") consoleFont.value = saved.consoleFont;
  applyTheme();
}

export function useTheme() {
  return {
    themeMode,
    grayScale,
    accentColor,
    iconTheme,
    radiusPreset,
    khmerFont,
    generalFont,
    consoleFont,
    GRAY_SCALES,
    ACCENT_COLORS,
    ICON_THEMES,
    RADIUS_PRESETS,
    KHMER_FONT_OPTIONS,
    GENERAL_FONT_OPTIONS,
    CONSOLE_FONT_OPTIONS,
    exportThemeState,
    hydrateThemeState,
  };
}
