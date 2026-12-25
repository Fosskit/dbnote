import { computed, reactive, ref, watch } from "vue";

export type PanelId = "explorer" | "queries" | "notebooks" | "sql-files" | "active-connections" | "snapshots";
export type DockZone = "left" | "inner-left" | "inner-right" | "right" | "inner-bottom" | "bottom";

export interface PanelPlacement {
  id: PanelId;
  title: string;
  visible: boolean;
  zone: DockZone;
  weight: number;
}

const STORAGE_KEY = "dbnote.workspaceLayout.v1";
const SIZES_KEY = "dbnote.workspaceSizes.v1";

const DEFAULT_SIZES: Record<DockZone, number> = {
  left: 272,
  "inner-left": 256,
  "inner-right": 256,
  right: 264,
  "inner-bottom": 220,
  bottom: 220,
};

const DEFAULT_PANELS: PanelPlacement[] = [
  { id: "explorer", title: "Connections", visible: true, zone: "left", weight: 1 },
  { id: "queries", title: "Queries", visible: false, zone: "inner-left", weight: 1 },
  { id: "notebooks", title: "Notebooks", visible: true, zone: "inner-left", weight: 1 },
  { id: "sql-files", title: "File Explorer", visible: true, zone: "right", weight: 1 },
  { id: "active-connections", title: "Active Sessions", visible: false, zone: "bottom", weight: 1 },
  { id: "snapshots", title: "Snapshots", visible: false, zone: "left", weight: 1 },
];

function loadInitialPanels(): PanelPlacement[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PANELS.map((p) => ({ ...p }));
    const parsed = JSON.parse(raw) as PanelPlacement[];
    const byId = new Map(parsed.map((p) => [p.id, p]));
    return DEFAULT_PANELS.map((def) => {
      const saved = byId.get(def.id);
      return saved
        ? {
            ...def,
            visible: !!saved.visible,
            zone: saved.zone,
            weight: typeof saved.weight === "number" && saved.weight > 0 ? saved.weight : 1,
          }
        : { ...def };
    });
  } catch {
    return DEFAULT_PANELS.map((p) => ({ ...p }));
  }
}

function loadInitialSizes(): Record<DockZone, number> {
  try {
    const raw = localStorage.getItem(SIZES_KEY);
    if (!raw) return { ...DEFAULT_SIZES };
    return { ...DEFAULT_SIZES, ...(JSON.parse(raw) as Partial<Record<DockZone, number>>) };
  } catch {
    return { ...DEFAULT_SIZES };
  }
}

const panels = reactive<PanelPlacement[]>(loadInitialPanels());
const zoneSizes = reactive<Record<DockZone, number>>(loadInitialSizes());
const draggingPanelId = ref<PanelId | null>(null);
const viewportWidth = ref(typeof window !== "undefined" ? window.innerWidth : 1280);
const viewportHeight = ref(typeof window !== "undefined" ? window.innerHeight : 800);

if (typeof window !== "undefined") {
  window.addEventListener("resize", () => {
    viewportWidth.value = window.innerWidth;
    viewportHeight.value = window.innerHeight;
  });
  if (!localStorage.getItem(STORAGE_KEY) && viewportWidth.value < 1024) {
    for (const p of panels) {
      if (p.id === "notebooks" || p.id === "sql-files") {
        p.visible = false;
      }
    }
  }
}

const isCompactViewport = computed(() => viewportWidth.value < 1024);
const ZONE_ORDER: DockZone[] = ["left", "inner-left", "right", "inner-right", "bottom", "inner-bottom"];

watch(
  panels,
  (val) => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(val));
  },
  { deep: true },
);

watch(
  zoneSizes,
  (val) => {
    localStorage.setItem(SIZES_KEY, JSON.stringify(val));
  },
  { deep: true },
);

export function useWorkspaceLayout() {
  function panelsInZone(zone: DockZone): PanelPlacement[] {
    return panels.filter((p) => p.visible && p.zone === zone);
  }

  function isPanelVisible(id: PanelId): boolean {
    return panels.find((p) => p.id === id)?.visible ?? false;
  }

  function togglePanel(id: PanelId): void {
    const target = panels.find((p) => p.id === id);
    if (!target) return;
    const nextVisible = !target.visible;
    if (nextVisible && viewportWidth.value < 768 && target.zone !== "bottom" && target.zone !== "inner-bottom") {
      for (const p of panels) {
        if (p.id !== id && p.zone !== "bottom" && p.zone !== "inner-bottom") {
          p.visible = false;
        }
      }
    }
    target.visible = nextVisible;
  }

  const lastVisibleByGroup: Record<"left" | "bottom", PanelId[]> = {
    left: [],
    bottom: [],
  };

  function toggleZone(group: "left" | "bottom"): void {
    const targetZones: DockZone[] = group === "left" ? ["left", "inner-left"] : ["bottom", "inner-bottom"];
    const inGroup = panels.filter((p) => targetZones.includes(p.zone));
    const currentlyVisible = inGroup.filter((p) => p.visible);

    if (currentlyVisible.length > 0) {
      lastVisibleByGroup[group] = currentlyVisible.map((p) => p.id);
      for (const p of currentlyVisible) {
        p.visible = false;
      }
      return;
    }

    const toRestore = lastVisibleByGroup[group].filter((id) => inGroup.some((p) => p.id === id));
    if (toRestore.length > 0) {
      for (const p of inGroup) {
        if (toRestore.includes(p.id)) p.visible = true;
      }
      return;
    }

    if (inGroup.length > 0) {
      inGroup[0].visible = true;
      return;
    }

    const fallbackId: PanelId = group === "left" ? "explorer" : "active-connections";
    const fallback = panels.find((p) => p.id === fallbackId);
    if (fallback) {
      fallback.zone = group === "left" ? "left" : "bottom";
      fallback.visible = true;
    }
  }

  function movePanelToZone(id: PanelId, zone: DockZone): void {
    const target = panels.find((p) => p.id === id);
    if (target) {
      target.zone = zone;
      target.visible = true;
    }
    draggingPanelId.value = null;
  }

  function movePanelToNextZone(id: PanelId): void {
    const target = panels.find((p) => p.id === id);
    if (!target) return;
    const idx = ZONE_ORDER.indexOf(target.zone);
    const nextZone = ZONE_ORDER[(idx + 1) % ZONE_ORDER.length];
    target.zone = nextZone;
    target.visible = true;
  }

  function effectiveZoneSize(zone: DockZone): number {
    const base = zoneSizes[zone];
    const isHorizontal = zone === "bottom" || zone === "inner-bottom";
    if (isHorizontal) {
      const maxH = Math.max(120, Math.floor(viewportHeight.value * 0.35));
      return Math.min(base, maxH);
    }
    const ratio = viewportWidth.value < 768 ? 0.78 : viewportWidth.value < 1024 ? 0.32 : 0.42;
    const maxW = Math.max(160, Math.floor(viewportWidth.value * ratio));
    return Math.min(base, maxW);
  }

  function startDrag(id: PanelId): void {
    draggingPanelId.value = id;
  }

  function endDrag(): void {
    draggingPanelId.value = null;
  }

  function setZoneSize(zone: DockZone, size: number): void {
    const isHorizontal = zone === "bottom" || zone === "inner-bottom";
    const min = isHorizontal ? 120 : 160;
    const max = isHorizontal ? 520 : 620;
    zoneSizes[zone] = Math.round(Math.min(max, Math.max(min, size)));
  }

  function hydrateLayout(savedPanels?: Array<Record<string, unknown>>, savedSizes?: Record<string, number>): void {
    if (Array.isArray(savedPanels) && savedPanels.length > 0) {
      const byId = new Map(savedPanels.map((p) => [String(p.id), p]));
      for (const p of panels) {
        const s = byId.get(p.id);
        if (s) {
          p.visible = Boolean(s.visible);
          if (typeof s.zone === "string") p.zone = s.zone as DockZone;
          if (typeof s.weight === "number" && s.weight > 0) p.weight = s.weight;
        }
      }
    }
    if (savedSizes && typeof savedSizes === "object") {
      for (const [z, v] of Object.entries(savedSizes)) {
        if (typeof v === "number" && z in zoneSizes) {
          zoneSizes[z as DockZone] = v;
        }
      }
    }
  }

  return {
    panels,
    zoneSizes,
    draggingPanelId,
    viewportWidth,
    isCompactViewport,
    panelsInZone,
    isPanelVisible,
    togglePanel,
    toggleZone,
    movePanelToZone,
    movePanelToNextZone,
    effectiveZoneSize,
    setZoneSize,
    startDrag,
    endDrag,
    hydrateLayout,
  };
}
