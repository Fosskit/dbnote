<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { ArrowLeftRight, GripVertical, X } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon, { type AppIconName } from "@/components/ui/AppIcon.vue";
import type { DockZone, PanelId, PanelPlacement } from "@/composables/useWorkspaceLayout";

const PANEL_ICON_META: Record<PanelId, { icon: AppIconName; color: string }> = {
  explorer: { icon: "database", color: "dbn-text-info" },
  queries: { icon: "query", color: "dbn-text-info" },
  notebooks: { icon: "notebook", color: "dbn-text-indigo" },
  "sql-files": { icon: "sql-files", color: "dbn-text-warning" },
  snapshots: { icon: "camera", color: "dbn-text-danger" },
  "active-connections": { icon: "activity", color: "dbn-text-success" },
};

const props = defineProps<{
  zone: DockZone;
  panels: PanelPlacement[];
  size: number;
  draggingPanelId: string | null;
  orientation?: "vertical" | "horizontal";
  panelQuickActions?: Partial<Record<PanelId, ContextMenuItem[]>>;
}>();

const emit = defineEmits<{
  (e: "start-drag", id: PanelPlacement["id"]): void;
  (e: "end-drag"): void;
  (e: "drop-zone", zone: DockZone): void;
  (e: "close-panel", id: PanelPlacement["id"]): void;
  (e: "cycle-zone", id: PanelPlacement["id"]): void;
  (e: "move-to-zone", payload: { id: PanelPlacement["id"]; zone: DockZone }): void;
  (e: "header-action", payload: { panelId: PanelPlacement["id"]; actionId: string }): void;
  (e: "resize", nextSize: number): void;
}>();

const DOCK_ZONES: { id: DockZone; label: string }[] = [
  { id: "left", label: "Left" },
  { id: "inner-left", label: "Inner Left" },
  { id: "inner-right", label: "Inner Right" },
  { id: "right", label: "Right" },
  { id: "inner-bottom", label: "Inner Bottom" },
  { id: "bottom", label: "Bottom" },
];

const headerMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  panel: PanelPlacement | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, panel: null, items: [] });

function openHeaderMenu(ev: MouseEvent, panel: PanelPlacement) {
  headerMenu.panel = panel;
  headerMenu.x = ev.clientX;
  headerMenu.y = ev.clientY;
  const quick = props.panelQuickActions?.[panel.id] ?? [];
  const items: ContextMenuItem[] = [];
  if (quick.length > 0) {
    items.push(...quick, { id: "div-quick", label: "", divider: true });
  }
  items.push(
    {
      id: "move-to-zone",
      label: "Move to Dock Zone",
      icon: "columns",
      children: DOCK_ZONES.map((z) => ({
        id: `zone:${z.id}`,
        label: z.label,
        checked: panel.zone === z.id,
      })),
    },
    { id: "div-hide", label: "", divider: true },
    { id: "hide-panel", label: "Hide Panel", icon: "trash", danger: true },
  );
  headerMenu.items = items;
  headerMenu.open = true;
}

function onSelectHeaderMenu(actionId: string) {
  const panel = headerMenu.panel;
  if (!panel) return;
  if (actionId === "hide-panel") {
    emit("close-panel", panel.id);
    return;
  }
  if (actionId.startsWith("zone:")) {
    emit("move-to-zone", { id: panel.id, zone: actionId.slice(5) as DockZone });
    return;
  }
  emit("header-action", { panelId: panel.id, actionId });
}

const hostRef = ref<HTMLElement | null>(null);
const isHorizontal = computed(() => props.orientation === "horizontal");

const containerStyle = computed(() => {
  if (props.panels.length === 0) return undefined;
  return isHorizontal.value ? { height: `${props.size}px` } : { width: `${props.size}px` };
});

const totalWeight = computed(() =>
  props.panels.reduce((acc, p) => acc + (p.weight > 0 ? p.weight : 1), 0),
);

function panelFlexStyle(panel: PanelPlacement) {
  if (props.panels.length <= 1) return { flex: "1 1 0%" };
  const w = panel.weight > 0 ? panel.weight : 1;
  const sum = totalWeight.value || 1;
  return { flex: `${(w / sum) * props.panels.length} 1 0%` };
}

const handlePositionClass = computed(() => {
  if (props.zone === "left" || props.zone === "inner-left") {
    return "top-0 right-0 bottom-0 w-1 cursor-col-resize";
  }
  if (props.zone === "right" || props.zone === "inner-right") {
    return "top-0 left-0 bottom-0 w-1 cursor-col-resize";
  }
  return "top-0 left-0 right-0 h-1 cursor-row-resize";
});

let activeMove: ((e: PointerEvent) => void) | null = null;
let activeUp: (() => void) | null = null;

function stopResize() {
  if (activeMove) window.removeEventListener("pointermove", activeMove);
  if (activeUp) {
    window.removeEventListener("pointerup", activeUp);
    window.removeEventListener("pointercancel", activeUp);
    window.removeEventListener("blur", activeUp);
  }
  activeMove = null;
  activeUp = null;
  document.body.style.userSelect = "";
}

function attachResizeListeners() {
  if (activeMove) window.addEventListener("pointermove", activeMove);
  if (activeUp) {
    window.addEventListener("pointerup", activeUp);
    window.addEventListener("pointercancel", activeUp);
    window.addEventListener("blur", activeUp);
  }
}

function startResize(event: PointerEvent) {
  event.preventDefault();
  const startCoord = isHorizontal.value ? event.clientY : event.clientX;
  const startSize = props.size;
  const sign =
    props.zone === "right" || props.zone === "inner-right" || props.zone === "bottom" || props.zone === "inner-bottom"
      ? -1
      : 1;

  document.body.style.userSelect = "none";

  activeMove = (moveEvent: PointerEvent) => {
    const currentCoord = isHorizontal.value ? moveEvent.clientY : moveEvent.clientX;
    const delta = (currentCoord - startCoord) * sign;
    emit("resize", startSize + delta);
  };

  activeUp = () => {
    stopResize();
  };

  attachResizeListeners();
}

function startSplitResize(event: PointerEvent, index: number) {
  event.preventDefault();
  const panelA = props.panels[index];
  const panelB = props.panels[index + 1];
  if (!panelA || !panelB || !hostRef.value) return;

  const rect = hostRef.value.getBoundingClientRect();
  const totalPx = isHorizontal.value ? rect.width : rect.height;
  if (totalPx <= 0) return;

  const totalWeight = props.panels.reduce((acc, p) => acc + (p.weight || 1), 0);
  const startCoord = isHorizontal.value ? event.clientX : event.clientY;
  const startWeightA = panelA.weight || 1;
  const startWeightB = panelB.weight || 1;
  const combinedWeight = startWeightA + startWeightB;
  const minWeight = Math.min(0.25, combinedWeight * 0.15);

  document.body.style.userSelect = "none";

  activeMove = (moveEvent: PointerEvent) => {
    const currentCoord = isHorizontal.value ? moveEvent.clientX : moveEvent.clientY;
    const deltaPx = currentCoord - startCoord;
    const deltaWeight = (deltaPx / totalPx) * totalWeight;
    const nextA = Math.max(minWeight, Math.min(combinedWeight - minWeight, startWeightA + deltaWeight));
    panelA.weight = Number(nextA.toFixed(4));
    panelB.weight = Number((combinedWeight - nextA).toFixed(4));
  };

  activeUp = () => {
    stopResize();
  };

  attachResizeListeners();
}

onBeforeUnmount(() => {
  stopResize();
});

function onDragStart(event: DragEvent, id: PanelPlacement["id"]) {
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", id);
  }
  emit("start-drag", id);
}
</script>

<template>
  <div
    ref="hostRef"
    v-if="panels.length > 0 || draggingPanelId"
    class="relative flex min-w-0 min-h-0 flex-shrink-0 dbn-canvas p-1"
    :style="containerStyle"
    :class="[
      isHorizontal ? 'flex-row w-full pt-0' : 'flex-col h-full max-md:fixed max-md:inset-y-9 max-md:left-11 max-md:z-40 max-md:p-0',
      zone === 'left' || zone === 'inner-left' ? 'pr-0' : '',
      zone === 'right' || zone === 'inner-right' ? 'pl-0' : '',
      panels.length === 0 ? (isHorizontal ? 'h-10 w-full' : 'w-12 h-full') : '',
    ]"
    @dragover.prevent
    @drop.prevent="emit('drop-zone', zone)"
  >
    <!-- Drop target overlay when dragging -->
    <div
      v-if="draggingPanelId"
      class="absolute inset-1 z-30 dbn-panel-card border-2 border-dashed flex items-center justify-center text-[11px] font-medium pointer-events-none"
      style="border-color: var(--dbn-accent); background-color: var(--dbn-accent-soft)"
    >
      Drop: {{ zone }}
    </div>

    <template v-for="(panel, idx) in panels" :key="panel.id">
      <div
        class="flex flex-col min-w-0 min-h-0 overflow-hidden dbn-panel-card border dbn-border dbn-panel max-md:shadow-2xl"
        :style="panelFlexStyle(panel)"
      >
        <!-- Draggable Panel Header -->
        <div
          class="h-8 px-2 border-b dbn-border dbn-elevated flex items-center justify-between text-[11px] font-semibold capitalize tracking-wide dbn-muted select-none flex-shrink-0"
          @contextmenu.prevent.stop="openHeaderMenu($event, panel)"
        >
          <span
            draggable="true"
            class="flex items-center gap-1.5 truncate flex-1 min-w-0 cursor-grab active:cursor-grabbing"
            @dragstart="onDragStart($event, panel.id)"
            @dragend="emit('end-drag')"
          >
            <GripVertical class="w-3 h-3 opacity-60 flex-shrink-0" />
            <AppIcon
              :name="PANEL_ICON_META[panel.id].icon"
              size-class="w-3.5 h-3.5 flex-shrink-0"
              :class="PANEL_ICON_META[panel.id].color"
            />
            <span class="truncate">{{ panel.title }}</span>
          </span>
          <div class="flex items-center gap-0.5 flex-shrink-0" @mousedown.stop>
            <slot name="actions" :panel-id="panel.id" />
            <button
              type="button"
              aria-label="Move panel to next dock zone"
              class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-text)] transition-colors"
              title="Move panel to next dock zone"
              @click.stop="emit('cycle-zone', panel.id)"
            >
              <ArrowLeftRight class="w-3 h-3" />
            </button>
            <button
              type="button"
              aria-label="Hide panel"
              class="w-6 h-6 flex items-center justify-center rounded dbn-hover hover:text-[var(--dbn-danger)] transition-colors"
              title="Hide panel"
              @click.stop="emit('close-panel', panel.id)"
            >
              <X class="w-3 h-3" />
            </button>
          </div>
        </div>

        <!-- Panel Body Slot -->
        <div class="flex-1 min-h-0 overflow-hidden flex flex-col">
          <slot :panel-id="panel.id" />
        </div>
      </div>

      <!-- Inter-panel Splitter (top/down for vertical zones, left/right for horizontal zones) -->
      <div
        v-if="idx < panels.length - 1"
        class="relative flex-shrink-0 rounded-full touch-none transition-colors hover:bg-[var(--dbn-accent)]/60 before:absolute before:-inset-1.5 before:content-['']"
        :class="isHorizontal ? 'w-1 h-full cursor-col-resize' : 'h-1 w-full cursor-row-resize'"
        title="Drag to resize split"
        @pointerdown="startSplitResize($event, idx)"
      />
    </template>

    <!-- Outer Zone Resize Handle -->
    <div
      v-if="panels.length > 0"
      class="absolute z-20 touch-none transition-colors hover:bg-[var(--dbn-accent)]/60 before:absolute before:-inset-1.5 before:content-['']"
      :class="handlePositionClass"
      title="Drag to resize zone"
      @pointerdown="startResize"
    />

    <AppContextMenu
      :open="headerMenu.open"
      :x="headerMenu.x"
      :y="headerMenu.y"
      :items="headerMenu.items"
      @close="headerMenu.open = false"
      @select="onSelectHeaderMenu"
    />
  </div>
</template>
