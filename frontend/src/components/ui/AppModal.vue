<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    ariaLabel?: string;
    ariaLabelledby?: string;
    zIndexClass?: string;
    alignTop?: boolean;
    closeOnBackdrop?: boolean;
    closeOnEscape?: boolean;
  }>(),
  {
    zIndexClass: "z-50",
    alignTop: false,
    closeOnBackdrop: true,
    closeOnEscape: true,
  },
);

const emit = defineEmits<{
  (e: "close"): void;
}>();

const dialogRef = ref<HTMLElement | null>(null);
let previousFocused: HTMLElement | null = null;

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not(:disabled)",
  "input:not(:disabled):not([type='hidden'])",
  "select:not(:disabled)",
  "textarea:not(:disabled)",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

function getFocusableElements(): HTMLElement[] {
  const container = dialogRef.value;
  if (!container) return [];
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
    (el) => el.offsetParent !== null || el === document.activeElement,
  );
}

function handleKeydown(event: KeyboardEvent) {
  if (!props.open) return;

  if (event.key === "Escape" && props.closeOnEscape) {
    event.preventDefault();
    event.stopPropagation();
    emit("close");
    return;
  }

  if (event.key === "Tab") {
    const focusables = getFocusableElements();
    if (focusables.length === 0) {
      event.preventDefault();
      dialogRef.value?.focus();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement as HTMLElement | null;

    if (event.shiftKey) {
      if (!active || active === first || !dialogRef.value?.contains(active)) {
        event.preventDefault();
        last.focus();
      }
    } else if (!active || active === last || !dialogRef.value?.contains(active)) {
      event.preventDefault();
      first.focus();
    }
  }
}

function attachListeners() {
  document.addEventListener("keydown", handleKeydown, true);
}

function detachListeners() {
  document.removeEventListener("keydown", handleKeydown, true);
}

watch(
  () => props.open,
  async (isOpen, wasOpen) => {
    if (isOpen && !wasOpen) {
      previousFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      attachListeners();
      await nextTick();
      const autoTarget = dialogRef.value?.querySelector<HTMLElement>("[autofocus], [data-autofocus]");
      if (autoTarget && (autoTarget.offsetParent !== null || autoTarget === document.activeElement)) {
        autoTarget.focus();
      } else {
        const focusables = getFocusableElements();
        if (focusables.length > 0) {
          focusables[0].focus();
        } else {
          dialogRef.value?.focus();
        }
      }
    } else if (!isOpen && wasOpen) {
      detachListeners();
      if (previousFocused && previousFocused.isConnected) {
        previousFocused.focus();
      }
      previousFocused = null;
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  detachListeners();
  if (previousFocused && previousFocused.isConnected) {
    previousFocused.focus();
  }
  previousFocused = null;
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 bg-black/60 backdrop-blur-[1px] flex justify-center p-4"
      :class="[zIndexClass, alignTop ? 'items-start pt-16' : 'items-center']"
      @pointerdown.self="closeOnBackdrop && emit('close')"
    >
      <div
        ref="dialogRef"
        role="dialog"
        aria-modal="true"
        :aria-label="ariaLabel"
        :aria-labelledby="ariaLabelledby"
        tabindex="-1"
        class="contents focus:outline-none"
      >
        <slot />
      </div>
    </div>
  </Teleport>
</template>
