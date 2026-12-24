<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import AppIcon, { type AppIconName } from "@/components/ui/AppIcon.vue";

export interface ContextMenuItem {
  id: string;
  label: string;
  icon?: AppIconName;
  danger?: boolean;
  divider?: boolean;
  disabled?: boolean;
  shortcut?: string;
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

const clampedPosition = computed(() => {
  const width = 220;
  const estHeight = Math.max(40, props.items.length * 30 + 12);
  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 800;
  const left = Math.min(props.x, Math.max(8, vw - width - 8));
  const top = Math.min(props.y, Math.max(8, vh - estHeight - 8));
  return { left: `${left}px`, top: `${top}px` };
});

function handleGlobalMouseDown(ev: MouseEvent) {
  if (!props.open) return;
  if (menuRef.value && menuRef.value.contains(ev.target as Node)) return;
  emit("close");
}

function handleGlobalKeyDown(ev: KeyboardEvent) {
  if (props.open && ev.key === "Escape") {
    ev.preventDefault();
    emit("close");
  }
}

function handleGlobalScroll() {
  if (props.open) emit("close");
}

onMounted(() => {
  window.addEventListener("mousedown", handleGlobalMouseDown, true);
  window.addEventListener("keydown", handleGlobalKeyDown, true);
  window.addEventListener("scroll", handleGlobalScroll, true);
});

onBeforeUnmount(() => {
  window.removeEventListener("mousedown", handleGlobalMouseDown, true);
  window.removeEventListener("keydown", handleGlobalKeyDown, true);
  window.removeEventListener("scroll", handleGlobalScroll, true);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      ref="menuRef"
      class="fixed z-[100] min-w-[205px] max-w-[260px] rounded-lg border dbn-border dbn-elevated shadow-2xl py-1 text-xs select-none"
      :style="clampedPosition"
      @contextmenu.prevent
    >
      <template v-for="item in items" :key="item.id">
        <div v-if="item.divider" class="my-1 border-t dbn-border" />
        <button
          v-else
          type="button"
          :disabled="item.disabled"
          class="w-full px-3 py-1.5 flex items-center justify-between gap-2 text-left hover:opacity-90 disabled:opacity-40"
          :class="item.danger ? 'text-rose-400' : ''"
          @click="
            emit('select', item.id);
            emit('close');
          "
        >
          <span class="flex items-center gap-2 truncate">
            <AppIcon v-if="item.icon" :name="item.icon" size-class="w-3.5 h-3.5 flex-shrink-0" />
            <span class="truncate">{{ item.label }}</span>
          </span>
          <span v-if="item.shortcut" class="text-[10px] dbn-muted font-mono">{{ item.shortcut }}</span>
        </button>
      </template>
    </div>
  </Teleport>
</template>
