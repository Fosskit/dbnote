<script setup lang="ts">
import { Check } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    label?: string;
    disabled?: boolean;
  }>(),
  {
    disabled: false,
  },
);

const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  (e: "change", value: boolean): void;
}>();

function toggle() {
  if (props.disabled) return;
  const next = !props.modelValue;
  emit("update:modelValue", next);
  emit("change", next);
}
</script>

<template>
  <button
    type="button"
    role="checkbox"
    :aria-checked="modelValue"
    :disabled="disabled"
    class="inline-flex items-center gap-2 text-xs select-none disabled:opacity-50 group"
    @click="toggle"
  >
    <span
      class="w-4 h-4 rounded border flex items-center justify-center flex-shrink-0 transition-colors"
      :class="modelValue ? 'dbn-accent-btn border-transparent' : 'dbn-input dbn-border'"
    >
      <Check v-if="modelValue" class="w-3 h-3 stroke-[2.5]" />
    </span>
    <slot>{{ label }}</slot>
  </button>
</template>
