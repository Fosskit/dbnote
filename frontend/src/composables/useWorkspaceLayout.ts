import { reactive, ref, watch } from "vue";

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
    if (target) target.visible = !target.visible;
  }

  function movePanelToZone(id: PanelId, zone: DockZone): void {
    const target = panels.find((p) => p.id === id);
    if (target) {
      target.zone = zone;
      target.visible = true;
    }
    draggingPanelId.value = null;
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
    panelsInZone,
    isPanelVisible,
    togglePanel,
    movePanelToZone,
    setZoneSize,
    startDrag,
    endDrag,
    hydrateLayout,
  };
}
