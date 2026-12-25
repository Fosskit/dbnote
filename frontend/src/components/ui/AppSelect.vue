<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Check, ChevronDown } from "lucide-vue-next";

export interface SelectOption<T extends string | number = string> {
  value: T;
  label: string;
  hint?: string;
  disabled?: boolean;
}

const props = withDefaults(
  defineProps<{
    modelValue: string | number | null | undefined;
    options: SelectOption<string | number>[];
    placeholder?: string;
    disabled?: boolean;
  }>(),
  {
    placeholder: "Select...",
    disabled: false,
  },
);

const emit = defineEmits<{
  (e: "update:modelValue", value: string | number): void;
  (e: "change", value: string | number): void;
}>();

let selectUid = 0;

const listboxId = `dbn-select-${++selectUid}`;
const open = ref(false);
const highlightedIndex = ref(-1);
const rootRef = ref<HTMLElement | null>(null);
const triggerRef = ref<HTMLButtonElement | null>(null);
const menuRef = ref<HTMLElement | null>(null);
const menuStyle = ref<Record<string, string>>({});

function updateMenuPosition() {
  const el = rootRef.value;
  if (!el) return;
  const rect = el.getBoundingClientRect();
  const estHeight = Math.min(224, Math.max(40, props.options.length * 30 + 8));
  const spaceBelow = window.innerHeight - rect.bottom;
  const openUp = spaceBelow < estHeight + 12 && rect.top > estHeight + 12;
  menuStyle.value = {
    left: `${rect.left}px`,
    width: `${rect.width}px`,
    top: openUp ? `${Math.max(8, rect.top - estHeight - 4)}px` : `${rect.bottom + 4}px`,
  };
}

function firstEnabledIndex(start = 0, dir: 1 | -1 = 1): number {
  const len = props.options.length;
  if (len === 0) return -1;
  for (let i = 0; i < len; i++) {
    const idx = (start + i * dir + len) % len;
    if (!props.options[idx]?.disabled) return idx;
  }
  return -1;
}

function openMenu() {
  if (props.disabled) return;
  open.value = true;
  const selectedIdx = props.options.findIndex((o) => o.value === props.modelValue && !o.disabled);
  highlightedIndex.value = selectedIdx >= 0 ? selectedIdx : firstEnabledIndex(0, 1);
  updateMenuPosition();
}

function toggleOpen() {
  if (props.disabled) return;
  if (open.value) {
    open.value = false;
  } else {
    openMenu();
  }
}

const selectedOption = computed(() =>
  props.options.find((opt) => opt.value === props.modelValue) ?? null,
);

function selectOption(opt: SelectOption<string | number>) {
  if (opt.disabled) return;
  emit("update:modelValue", opt.value);
  emit("change", opt.value);
  open.value = false;
  triggerRef.value?.focus();
}

function handleTriggerKeydown(event: KeyboardEvent) {
  if (props.disabled) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (!open.value) {
      openMenu();
    } else {
      const dir = event.key === "ArrowDown" ? 1 : -1;
      const start = highlightedIndex.value >= 0 ? highlightedIndex.value + dir : 0;
      highlightedIndex.value = firstEnabledIndex(start, dir);
    }
  } else if (event.key === "Home" && open.value) {
    event.preventDefault();
    highlightedIndex.value = firstEnabledIndex(0, 1);
  } else if (event.key === "End" && open.value) {
    event.preventDefault();
    highlightedIndex.value = firstEnabledIndex(props.options.length - 1, -1);
  } else if (event.key === "Enter" || event.key === " ") {
    if (open.value && highlightedIndex.value >= 0) {
      event.preventDefault();
      const target = props.options[highlightedIndex.value];
      if (target) selectOption(target);
    } else if (event.key === " ") {
      event.preventDefault();
      openMenu();
    }
  } else if (event.key === "Escape" && open.value) {
    event.preventDefault();
    open.value = false;
    triggerRef.value?.focus();
  }
}

function handleOutsideClick(event: MouseEvent) {
  if (!open.value) return;
  const target = event.target as Node | null;
  if (
    target &&
    rootRef.value &&
    !rootRef.value.contains(target) &&
    (!menuRef.value || !menuRef.value.contains(target))
  ) {
    open.value = false;
  }
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === "Escape" && open.value) {
    open.value = false;
    triggerRef.value?.focus();
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleOutsideClick);
  document.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleOutsideClick);
  document.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <div ref="rootRef" class="relative w-full text-xs">
    <button
      ref="triggerRef"
      type="button"
      :disabled="disabled"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="listboxId"
      class="w-full flex items-center justify-between gap-2 border dbn-input dbn-border px-2.5 py-1.5 text-left focus:outline-none focus:ring-1 focus:ring-[var(--dbn-accent)] disabled:opacity-50 transition-colors"
      :class="{ 'border-[var(--dbn-accent)]': open }"
      @click="toggleOpen"
      @keydown="handleTriggerKeydown"
    >
      <span class="truncate" :class="selectedOption ? '' : 'dbn-muted'">
        {{ selectedOption ? selectedOption.label : placeholder }}
      </span>
      <ChevronDown
        class="w-3.5 h-3.5 dbn-muted flex-shrink-0 transition-transform"
        :class="{ 'rotate-180': open }"
      />
    </button>

    <Teleport to="body">
      <div
        v-if="open"
        :id="listboxId"
        ref="menuRef"
        role="listbox"
        :style="{ ...menuStyle, borderRadius: 'var(--dbn-radius-input)' }"
        class="fixed z-[120] max-h-56 overflow-y-auto border dbn-elevated dbn-border p-1 shadow-xl text-xs"
      >
        <button
          v-for="(opt, idx) in options"
          :key="String(opt.value)"
          type="button"
          role="option"
          :aria-selected="opt.value === modelValue"
          :disabled="opt.disabled"
          class="w-full flex items-center justify-between gap-2 px-2 py-1.5 text-left transition-colors"
          :class="[
            opt.value === modelValue ? 'dbn-accent-active font-medium' : idx === highlightedIndex ? 'bg-[var(--dbn-accent-soft)]' : 'dbn-option-hover',
            opt.disabled ? 'opacity-40' : '',
          ]"
          @mouseenter="highlightedIndex = idx"
          @click="selectOption(opt)"
        >
          <span class="truncate">
            <span>{{ opt.label }}</span>
            <span v-if="opt.hint" class="ml-1.5 text-[11px] dbn-muted">{{ opt.hint }}</span>
          </span>
          <Check v-if="opt.value === modelValue" class="w-3.5 h-3.5 flex-shrink-0" style="color: var(--dbn-accent)" />
        </button>
      </div>
    </Teleport>
  </div>
</template>
