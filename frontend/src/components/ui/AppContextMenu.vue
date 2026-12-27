<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Check, ChevronRight } from "lucide-vue-next";
import AppIcon, { type AppIconName } from "@/components/ui/AppIcon.vue";
import { registerContextMenu, type ContextMenuRegistration } from "./contextMenuRegistry";

export interface ContextMenuItem {
  id: string;
  label: string;
  icon?: AppIconName;
  danger?: boolean;
  divider?: boolean;
  disabled?: boolean;
  shortcut?: string;
  checked?: boolean;
  children?: ContextMenuItem[];
}

const props = defineProps<{
  open: boolean;
  x: number;
  y: number;
  items: ContextMenuItem[];
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "select", id: string): void;
}>();

const menuRef = ref<HTMLElement | null>(null);
const subRef = ref<HTMLElement | null>(null);
const clampedPos = ref({ left: 0, top: 0 });
const activeSubItem = ref<ContextMenuItem | null>(null);
const activeSubParentIdx = ref<number | null>(null);
const subPos = ref({ left: 0, top: 0 });
let subCloseTimer: ReturnType<typeof setTimeout> | null = null;
let registration: ContextMenuRegistration | null = null;

function clearSubCloseTimer() {
  if (subCloseTimer) {
    clearTimeout(subCloseTimer);
    subCloseTimer = null;
  }
}

function scheduleSubClose() {
  clearSubCloseTimer();
  subCloseTimer = setTimeout(() => {
    activeSubItem.value = null;
    activeSubParentIdx.value = null;
  }, 150);
}

const fallbackPos = computed(() => {
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  return {
    left: Math.max(8, Math.min(props.x, vw - 228)),
    top: Math.max(8, Math.min(props.y, vh - Math.max(40, props.items.length * 30 + 12) - 8)),
  };
});

function updateClampedPosition() {
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const rect = menuRef.value?.getBoundingClientRect();
  const w = rect?.width ?? 220;
  const h = rect?.height ?? Math.max(40, props.items.length * 30 + 12);
  clampedPos.value = {
    left: Math.max(8, Math.min(props.x, vw - w - 8)),
    top: Math.max(8, Math.min(props.y, vh - h - 8)),
  };
}

async function openSubmenu(item: ContextMenuItem, rowEl: HTMLElement | null) {
  clearSubCloseTimer();
  if (!item.children?.length || item.disabled || !rowEl) {
    activeSubItem.value = null;
    activeSubParentIdx.value = null;
    return;
  }
  activeSubItem.value = item;
  activeSubParentIdx.value = rowEl.dataset.menuIdx ? Number(rowEl.dataset.menuIdx) : null;
  const rowRect = rowEl.getBoundingClientRect();
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  subPos.value = { left: rowRect.right + 2, top: rowRect.top - 4 };
  await nextTick();
  const subRect = subRef.value?.getBoundingClientRect();
  if (!subRect) return;
  let left = rowRect.right + 2;
  if (left + subRect.width > vw - 8) {
    left = Math.max(8, rowRect.left - subRect.width - 2);
  }
  const top = Math.max(8, Math.min(rowRect.top - 4, vh - subRect.height - 8));
  subPos.value = { left, top };
}

function handleItemPointerEnter(item: ContextMenuItem, ev: PointerEvent) {
  if (item.children?.length && !item.disabled) {
    void openSubmenu(item, ev.currentTarget as HTMLElement);
  } else {
    scheduleSubClose();
  }
}

function handleItemClick(item: ContextMenuItem, ev: MouseEvent) {
  if (item.disabled) return;
  if (item.children?.length) {
    void openSubmenu(item, ev.currentTarget as HTMLElement);
    return;
  }
  emit("select", item.id);
  emit("close");
}

function handleSubItemClick(sub: ContextMenuItem) {
  if (sub.disabled) return;
  emit("select", sub.id);
  emit("close");
}

function handleGlobalMouseDown(ev: PointerEvent) {
  if (!props.open) return;
  const target = ev.target as Node;
  if (menuRef.value?.contains(target) || subRef.value?.contains(target)) return;
  emit("close");
}

function focusSubParentOrFirst() {
  const parentBtn =
    activeSubParentIdx.value !== null
      ? menuRef.value?.querySelector<HTMLButtonElement>(`[role="menuitem"][data-menu-idx="${activeSubParentIdx.value}"]:not(:disabled)`)
      : null;
  (parentBtn ?? menuRef.value?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)'))?.focus();
}

function handleGlobalKeyDown(ev: KeyboardEvent) {
  if (!props.open) return;
  if (ev.key === "Escape") {
    ev.preventDefault();
    if (activeSubItem.value) {
      activeSubItem.value = null;
      focusSubParentOrFirst();
      activeSubParentIdx.value = null;
      return;
    }
    emit("close");
    return;
  }
  const activeContainer = activeSubItem.value && subRef.value?.contains(document.activeElement) ? subRef.value : menuRef.value;
  const items = Array.from(activeContainer?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not(:disabled)') ?? []);
  if (items.length === 0) return;
  const activeIdx = items.indexOf(document.activeElement as HTMLButtonElement);
  if (ev.key === "ArrowDown") {
    ev.preventDefault();
    items[(activeIdx + 1) % items.length].focus();
  } else if (ev.key === "ArrowUp") {
    ev.preventDefault();
    items[(activeIdx - 1 + items.length) % items.length].focus();
  } else if (ev.key === "ArrowRight" && !subRef.value?.contains(document.activeElement)) {
    const focusedEl = document.activeElement as HTMLElement | null;
    const itemIdx = focusedEl?.dataset.menuIdx ? Number(focusedEl.dataset.menuIdx) : -1;
    const item = props.items[itemIdx];
    if (item?.children?.length) {
      ev.preventDefault();
      void openSubmenu(item, focusedEl).then(() => {
        subRef.value?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)')?.focus();
      });
    }
  } else if (ev.key === "ArrowLeft" && subRef.value?.contains(document.activeElement)) {
    ev.preventDefault();
    activeSubItem.value = null;
    focusSubParentOrFirst();
    activeSubParentIdx.value = null;
  } else if (ev.key === "Home") {
    ev.preventDefault();
    items[0].focus();
  } else if (ev.key === "End") {
    ev.preventDefault();
    items[items.length - 1].focus();
  }
}

watch(
  () => [props.open, props.x, props.y, props.items.length] as const,
  async ([isOpen]) => {
    if (!isOpen) {
      clearSubCloseTimer();
      activeSubItem.value = null;
      activeSubParentIdx.value = null;
      registration?.setOpen(false);
      return;
    }
    registration?.activate();
    clampedPos.value = fallbackPos.value;
    activeSubItem.value = null;
    activeSubParentIdx.value = null;
    await nextTick();
    updateClampedPosition();
    const first = menuRef.value?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)');
    first?.focus();
  },
);

onMounted(() => {
  registration = registerContextMenu(() => emit("close"));
  window.addEventListener("pointerdown", handleGlobalMouseDown, true);
  window.addEventListener("keydown", handleGlobalKeyDown, true);
});

onBeforeUnmount(() => {
  clearSubCloseTimer();
  registration?.dispose();
  registration = null;
  window.removeEventListener("pointerdown", handleGlobalMouseDown, true);
  window.removeEventListener("keydown", handleGlobalKeyDown, true);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      ref="menuRef"
      role="menu"
      data-dbn-context-menu
      class="fixed z-[100] min-w-[205px] max-w-[280px] max-h-[calc(100vh-16px)] overflow-y-auto rounded-lg border dbn-border dbn-elevated shadow-2xl py-1 px-1 text-xs select-none"
      :style="{ left: `${clampedPos.left}px`, top: `${clampedPos.top}px` }"
      @contextmenu.prevent
    >
      <template v-for="(item, idx) in items" :key="`${item.id}-${idx}`">
        <div v-if="item.divider" role="separator" class="my-1 border-t dbn-border" />
        <button
          v-else
          type="button"
          role="menuitem"
          :data-menu-idx="idx"
          :aria-haspopup="item.children?.length ? 'menu' : undefined"
          :aria-expanded="item.children?.length ? activeSubItem?.id === item.id : undefined"
          :disabled="item.disabled"
          class="w-full px-2.5 py-1.5 rounded flex items-center justify-between gap-2 text-left dbn-hover disabled:opacity-40"
          :class="item.danger ? 'dbn-text-danger' : ''"
          @pointerenter="handleItemPointerEnter(item, $event)"
          @click="handleItemClick(item, $event)"
        >
          <span class="flex items-center gap-2 truncate">
            <AppIcon v-if="item.icon" :name="item.icon" size-class="w-3.5 h-3.5 flex-shrink-0" />
            <Check v-else-if="item.checked" class="w-3.5 h-3.5 flex-shrink-0 dbn-text-info" />
            <span class="truncate">{{ item.label }}</span>
          </span>
          <span class="flex items-center gap-1.5 flex-shrink-0">
            <span v-if="item.shortcut" class="text-[11px] dbn-muted font-mono">{{ item.shortcut }}</span>
            <ChevronRight v-if="item.children?.length" class="w-3.5 h-3.5 dbn-muted" />
          </span>
        </button>
      </template>
    </div>

    <div
      v-if="open && activeSubItem?.children?.length"
      ref="subRef"
      role="menu"
      data-dbn-context-menu
      class="fixed z-[101] min-w-[180px] max-w-[260px] max-h-[calc(100vh-16px)] overflow-y-auto rounded-lg border dbn-border dbn-elevated shadow-2xl py-1 px-1 text-xs select-none"
      :style="{ left: `${subPos.left}px`, top: `${subPos.top}px` }"
      @pointerenter="clearSubCloseTimer()"
      @pointerleave="scheduleSubClose()"
      @contextmenu.prevent
    >
      <template v-for="(sub, sIdx) in activeSubItem.children" :key="`${sub.id}-${sIdx}`">
        <div v-if="sub.divider" role="separator" class="my-1 border-t dbn-border" />
        <button
          v-else
          type="button"
          role="menuitem"
          :disabled="sub.disabled"
          class="w-full px-2.5 py-1.5 rounded flex items-center justify-between gap-2 text-left dbn-hover disabled:opacity-40"
          :class="sub.danger ? 'dbn-text-danger' : ''"
          @click="handleSubItemClick(sub)"
        >
          <span class="flex items-center gap-2 truncate">
            <Check v-if="sub.checked" class="w-3.5 h-3.5 flex-shrink-0 dbn-text-info" />
            <AppIcon v-else-if="sub.icon" :name="sub.icon" size-class="w-3.5 h-3.5 flex-shrink-0" />
            <span class="truncate">{{ sub.label }}</span>
          </span>
          <span v-if="sub.shortcut" class="text-[11px] dbn-muted font-mono">{{ sub.shortcut }}</span>
        </button>
      </template>
    </div>
  </Teleport>
</template>
