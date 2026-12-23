import { ref, watch } from "vue";

export type ThemeMode = "dark" | "light";
export type GrayScaleId = "neutral" | "zinc" | "slate" | "stone";
export type AccentColorId = "indigo" | "blue" | "emerald" | "amber" | "rose" | "violet";
export type IconThemeId = "lucide" | "mdi" | "heroicons" | "fa6-solid" | "solar";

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
      canvas: "#0a0a0a",
      rail: "#0e0e0e",
      panel: "#141414",
      elevated: "#1c1c1c",
      input: "#111111",
      border: "rgb(38 38 38)",
      text: "#fafafa",
      muted: "#a3a3a3",
      scroll: "rgb(64 64 64 / 0.85)",
    },
    light: {
      canvas: "#fafafa",
      rail: "#ebebeb",
      panel: "#f3f3f3",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(212 212 212)",
      text: "#171717",
      muted: "#525252",
      scroll: "rgb(163 163 163 / 0.85)",
    },
  },
  zinc: {
    dark: {
      canvas: "#09090b",
      rail: "#0d0d10",
      panel: "#131316",
      elevated: "#1b1b1f",
      input: "#101013",
      border: "rgb(39 39 42)",
      text: "#fafafa",
      muted: "#a1a1aa",
      scroll: "rgb(63 63 70 / 0.85)",
    },
    light: {
      canvas: "#fafafa",
      rail: "#ececee",
      panel: "#f4f4f5",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(212 212 216)",
      text: "#18181b",
      muted: "#52525b",
      scroll: "rgb(161 161 170 / 0.85)",
    },
  },
  slate: {
    dark: {
      canvas: "#090d16",
      rail: "#0b101b",
      panel: "#0f1523",
      elevated: "#151e32",
      input: "#0b1120",
      border: "rgb(30 41 59 / 0.85)",
      text: "#f1f5f9",
      muted: "#94a3b8",
      scroll: "rgb(51 65 85 / 0.85)",
    },
    light: {
      canvas: "#f8fafc",
      rail: "#e2e8f0",
      panel: "#f1f5f9",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(203 213 225)",
      text: "#0f172a",
      muted: "#475569",
      scroll: "rgb(148 163 184 / 0.85)",
    },
  },
  stone: {
    dark: {
      canvas: "#0c0a09",
      rail: "#110f0e",
      panel: "#171412",
      elevated: "#211d1a",
      input: "#13100f",
      border: "rgb(41 37 36)",
      text: "#fafaf9",
      muted: "#a8a29e",
      scroll: "rgb(68 64 60 / 0.85)",
    },
    light: {
      canvas: "#fafaf9",
      rail: "#eceae6",
      panel: "#f5f5f4",
      elevated: "#ffffff",
      input: "#ffffff",
      border: "rgb(214 211 209)",
      text: "#1c1917",
      muted: "#57534e",
      scroll: "rgb(168 162 158 / 0.85)",
    },
  },
};

const MODE_KEY = "dbnote.themeMode";
const GRAY_KEY = "dbnote.grayScale";
const ACCENT_KEY = "dbnote.accentColor";
const ICON_KEY = "dbnote.iconTheme";

const themeMode = ref<ThemeMode>((localStorage.getItem(MODE_KEY) as ThemeMode) || "dark");
const grayScale = ref<GrayScaleId>((localStorage.getItem(GRAY_KEY) as GrayScaleId) || "zinc");
const accentColor = ref<AccentColorId>((localStorage.getItem(ACCENT_KEY) as AccentColorId) || "indigo");
const iconTheme = ref<IconThemeId>((localStorage.getItem(ICON_KEY) as IconThemeId) || "lucide");

function applyTheme() {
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
}

applyTheme();

watch([themeMode, grayScale, accentColor], () => {
  localStorage.setItem(MODE_KEY, themeMode.value);
  localStorage.setItem(GRAY_KEY, grayScale.value);
  localStorage.setItem(ACCENT_KEY, accentColor.value);
  applyTheme();
});

watch(iconTheme, (next) => {
  localStorage.setItem(ICON_KEY, next);
});

export function useTheme() {
  return {
    themeMode,
    grayScale,
    accentColor,
    iconTheme,
    GRAY_SCALES,
    ACCENT_COLORS,
    ICON_THEMES,
  };
}
