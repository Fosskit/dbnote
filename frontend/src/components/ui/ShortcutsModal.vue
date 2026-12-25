<script setup lang="ts">
import { Keyboard, X } from "lucide-vue-next";
import AppModal from "./AppModal.vue";

defineProps<{
  open: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
}>();

interface ShortcutItem {
  keys: string[];
  label: string;
}

interface ShortcutGroup {
  title: string;
  items: ShortcutItem[];
}

const GROUPS: ShortcutGroup[] = [
  {
    title: "Tabs & Window",
    items: [
      { keys: ["Ctrl", "W"], label: "Close active tab (or app when empty)" },
      { keys: ["Ctrl", "Shift", "T"], label: "Reopen last closed tab" },
      { keys: ["Ctrl", "Alt", "N"], label: "New query tab" },
      { keys: ["Ctrl", "Tab"], label: "Next open tab" },
      { keys: ["Ctrl", "Shift", "Tab"], label: "Previous open tab" },
      { keys: ["Ctrl", "1–8"], label: "Jump to tab 1–8" },
      { keys: ["Ctrl", "9"], label: "Jump to last tab" },
      { keys: ["Alt", "Shift", "← / →"], label: "Reorder focused tab" },
      { keys: ["Middle-click"], label: "Close clicked tab" },
    ],
  },
  {
    title: "Quick Search & Layout",
    items: [
      { keys: ["Ctrl", "T"], label: "Find tables" },
      { keys: ["Ctrl", "Q"], label: "Find saved queries" },
      { keys: ["Ctrl", "N"], label: "Find notebooks" },
      { keys: ["Ctrl", "F"], label: "Find SQL files (outside editor)" },
      { keys: ["Ctrl", "Shift", "F"], label: "Search across content" },
      { keys: ["Ctrl", "B"], label: "Toggle left sidebar" },
      { keys: ["Ctrl", "J"], label: "Toggle bottom panel" },
      { keys: ["F1"], label: "Keyboard shortcuts" },
    ],
  },
  {
    title: "SQL Editor",
    items: [
      { keys: ["Ctrl", "Enter"], label: "Run query or statement at cursor" },
      { keys: ["Ctrl", "S"], label: "Save active query or SQL file" },
      { keys: ["Ctrl", "F"], label: "Find in editor" },
      { keys: ["Ctrl", "H / R"], label: "Find & Replace" },
      { keys: ["Ctrl", "Click"], label: "Open table data tab" },
      { keys: ["Shift", "Alt", "F"], label: "Format SQL" },
      { keys: ["Ctrl", "/"], label: "Toggle line comment" },
      { keys: ["Ctrl", "D"], label: "Duplicate line" },
      { keys: ["Alt", "↑"], label: "Expand smart selection" },
      { keys: ["Ctrl", "Shift", "L"], label: "Select current statement" },
    ],
  },
];
</script>

<template>
  <AppModal :open="open" aria-label="Keyboard Shortcuts" @close="emit('close')">
    <div class="w-full max-w-3xl dbn-panel border dbn-border rounded-xl shadow-2xl overflow-hidden flex flex-col text-xs">
      <header class="flex items-center justify-between px-4 py-3 border-b dbn-border dbn-elevated flex-shrink-0">
        <div class="flex items-center gap-2">
          <Keyboard class="w-4 h-4 dbn-text-info" />
          <h2 class="text-sm font-semibold">Keyboard Shortcuts</h2>
        </div>
        <button
          type="button"
          aria-label="Close keyboard shortcuts"
          class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover hover:text-[var(--dbn-text)]"
          @click="emit('close')"
        >
          <X class="w-4 h-4" />
        </button>
      </header>

      <div class="p-4 max-h-[72vh] overflow-y-auto grid grid-cols-1 md:grid-cols-2 gap-5">
        <section
          v-for="group in GROUPS"
          :key="group.title"
          class="space-y-2"
          :class="group.title === 'SQL Editor' ? 'md:col-span-2' : ''"
        >
          <h3 class="text-[11px] font-semibold uppercase tracking-wider dbn-muted border-b dbn-border pb-1">
            {{ group.title }}
          </h3>
          <div
            class="grid gap-1.5"
            :class="group.title === 'SQL Editor' ? 'grid-cols-1 sm:grid-cols-2 gap-x-6' : 'grid-cols-1'"
          >
            <div
              v-for="item in group.items"
              :key="`${group.title}-${item.label}`"
              class="flex items-center justify-between gap-3 py-1"
            >
              <span class="dbn-muted truncate">{{ item.label }}</span>
              <span class="flex items-center gap-1 flex-shrink-0">
                <kbd
                  v-for="k in item.keys"
                  :key="k"
                  class="px-1.5 py-0.5 rounded border dbn-border dbn-elevated font-mono text-[11px] text-[var(--dbn-text)]"
                >
                  {{ k }}
                </kbd>
              </span>
            </div>
          </div>
        </section>
      </div>
    </div>
  </AppModal>
</template>
