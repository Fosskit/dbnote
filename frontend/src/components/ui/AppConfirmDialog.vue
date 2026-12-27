<script setup lang="ts">
import AppIcon from "@/components/ui/AppIcon.vue";
import AppModal from "@/components/ui/AppModal.vue";
import { confirmState, promptState, resolveConfirm, resolvePrompt } from "@/composables/useConfirm";

function submitPrompt() {
  const trimmed = promptState.value.trim();
  if (!trimmed) return;
  resolvePrompt(trimmed);
}
</script>

<template>
  <AppModal
    :open="confirmState.open"
    z-index-class="z-[115]"
    :aria-label="confirmState.title"
    @close="resolveConfirm(false)"
  >
    <div class="w-full max-w-sm rounded-xl border dbn-border dbn-panel shadow-2xl overflow-hidden text-xs">
      <div class="px-4 py-3 border-b dbn-border dbn-elevated flex items-center gap-2 font-semibold">
        <AppIcon
          :name="confirmState.danger ? 'trash' : 'shield'"
          size-class="w-4 h-4"
          :class="confirmState.danger ? 'dbn-text-danger' : 'dbn-text-warning'"
        />
        <span class="truncate">{{ confirmState.title }}</span>
      </div>
      <div class="px-4 py-3.5 dbn-muted leading-relaxed whitespace-pre-wrap">
        {{ confirmState.message }}
      </div>
      <div class="px-4 py-2.5 border-t dbn-border dbn-elevated flex items-center justify-end gap-2">
        <button
          type="button"
          data-autofocus
          class="px-3 py-1.5 rounded border dbn-border dbn-panel dbn-hover"
          @click="resolveConfirm(false)"
        >
          {{ confirmState.cancelLabel }}
        </button>
        <button
          type="button"
          class="px-3 py-1.5 rounded font-medium"
          :class="confirmState.danger ? 'dbn-btn-danger' : 'dbn-accent-btn'"
          @click="resolveConfirm(true)"
        >
          {{ confirmState.confirmLabel }}
        </button>
      </div>
    </div>
  </AppModal>

  <AppModal
    :open="promptState.open"
    z-index-class="z-[115]"
    :aria-label="promptState.title"
    @close="resolvePrompt(null)"
  >
    <div class="w-full max-w-sm rounded-xl border dbn-border dbn-panel shadow-2xl overflow-hidden text-xs">
      <div class="px-4 py-3 border-b dbn-border dbn-elevated flex items-center gap-2 font-semibold">
        <AppIcon name="edit" size-class="w-4 h-4 dbn-text-info" />
        <span class="truncate">{{ promptState.title }}</span>
      </div>
      <div class="px-4 py-3.5 space-y-2">
        <div v-if="promptState.message" class="dbn-muted leading-relaxed whitespace-pre-wrap">
          {{ promptState.message }}
        </div>
        <input
          v-model="promptState.value"
          data-autofocus
          type="text"
          class="w-full rounded border dbn-input px-2.5 py-1.5 text-xs focus:outline-none focus:border-[var(--dbn-accent)]"
          :placeholder="promptState.placeholder"
          @keydown.enter.prevent="submitPrompt"
        />
      </div>
      <div class="px-4 py-2.5 border-t dbn-border dbn-elevated flex items-center justify-end gap-2">
        <button
          type="button"
          class="px-3 py-1.5 rounded border dbn-border dbn-panel dbn-hover"
          @click="resolvePrompt(null)"
        >
          {{ promptState.cancelLabel }}
        </button>
        <button
          type="button"
          :disabled="!promptState.value.trim()"
          class="px-3 py-1.5 rounded font-medium dbn-accent-btn disabled:opacity-40"
          @click="submitPrompt"
        >
          {{ promptState.confirmLabel }}
        </button>
      </div>
    </div>
  </AppModal>
</template>
