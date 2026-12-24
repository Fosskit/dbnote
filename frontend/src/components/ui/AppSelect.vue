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

const open = ref(false);
const rootRef = ref<HTMLElement | null>(null);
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

function toggleOpen() {
  if (props.disabled) return;
  open.value = !open.value;
  if (open.value) updateMenuPosition();
}

const selectedOption = computed(() =>
  props.options.find((opt) => opt.value === props.modelValue) ?? null,
);

function selectOption(opt: SelectOption<string | number>) {
  if (opt.disabled) return;
  emit("update:modelValue", opt.value);
  emit("change", opt.value);
  open.value = false;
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
  }
}

onMounted(() => {
  document.addEventListener("mousedown", handleOutsideClick);
  document.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("mousedown", handleOutsideClick);
  document.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <div ref="rootRef" class="relative w-full text-xs">
    <button
      type="button"
      :disabled="disabled"
      class="w-full flex items-center justify-between gap-2 border dbn-input dbn-border px-2.5 py-1.5 text-left focus:outline-none focus:ring-1 focus:ring-[var(--dbn-accent)] disabled:opacity-50 transition-colors"
      :class="{ 'border-[var(--dbn-accent)]': open }"
      @click="toggleOpen"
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
        ref="menuRef"
        :style="{ ...menuStyle, borderRadius: 'var(--dbn-radius-input)' }"
        class="fixed z-[120] max-h-56 overflow-y-auto border dbn-elevated dbn-border p-1 shadow-xl text-xs"
      >
        <button
          v-for="opt in options"
          :key="String(opt.value)"
          type="button"
          :disabled="opt.disabled"
          class="w-full flex items-center justify-between gap-2 px-2 py-1.5 text-left transition-colors"
          :class="[
            opt.value === modelValue ? 'dbn-accent-active font-medium' : 'dbn-option-hover',
            opt.disabled ? 'opacity-40' : '',
          ]"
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
