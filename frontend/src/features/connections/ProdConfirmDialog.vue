<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { AlertTriangle, X } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import AppModal from "@/components/ui/AppModal.vue";

const props = defineProps<{
  open: boolean;
  connectionName: string;
  database?: string;
  sql: string;
  risk: "write" | "destructive";
}>();

const emit = defineEmits<{
  (e: "cancel"): void;
  (e: "confirm", allowDestructive: boolean): void;
}>();

const confirmInput = ref("");

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) confirmInput.value = "";
  },
);

const requiresTypedConfirm = computed(() => props.risk === "destructive");
const canConfirm = computed(() => {
  if (!requiresTypedConfirm.value) return true;
  const typed = confirmInput.value.trim();
  return typed === props.connectionName || typed.toUpperCase() === "CONFIRM";
});
</script>

<template>
  <AppModal :open="open" z-index-class="z-[110]" aria-label="Production query confirmation" @close="emit('cancel')">
    <div class="w-full max-w-lg dbn-panel border border-rose-500/50 rounded-xl shadow-2xl overflow-hidden text-xs">
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border bg-rose-500/10">
        <div class="flex items-center gap-2 dbn-text-danger font-semibold text-sm">
          <AppIcon name="shield" size-class="w-4 h-4 text-rose-400" />
          <span>
            {{ risk === "destructive" ? "Destructive Query on PRODUCTION" : "Write Query on PRODUCTION" }}
          </span>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('cancel')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <div class="p-4 space-y-3">
        <div class="flex items-start gap-2.5 rounded-lg border dbn-alert-error p-3">
          <AlertTriangle class="w-4 h-4 text-rose-400 flex-shrink-0 mt-0.5" />
          <div class="space-y-1">
            <div>
              You are about to execute a <strong class="uppercase">{{ risk }}</strong> statement on
              <strong>{{ connectionName }}</strong>
              <span v-if="database" class="font-mono"> ({{ database }})</span>.
            </div>
            <div v-if="risk === 'destructive'" class="text-[11px] dbn-text-danger">
              This operation can permanently drop objects or modify/delete all rows.
            </div>
          </div>
        </div>

        <div class="space-y-1">
          <div class="text-[10px] uppercase dbn-muted font-semibold">SQL Preview</div>
          <pre class="max-h-40 overflow-auto rounded border dbn-border dbn-input p-2.5 font-mono text-[11px] whitespace-pre-wrap">{{ sql }}</pre>
        </div>

        <div v-if="requiresTypedConfirm" class="space-y-1.5">
          <label class="text-[11px] dbn-muted">
            Type <strong class="font-mono dbn-text-danger">{{ connectionName }}</strong> or
            <strong class="font-mono dbn-text-danger">CONFIRM</strong> to proceed:
          </label>
          <input
            v-model="confirmInput"
            class="w-full rounded border border-rose-500/40 dbn-input px-2.5 py-1.5 text-xs font-mono focus:ring-1 focus:ring-[var(--dbn-accent)]"
            placeholder="Type connection name or CONFIRM..."
            @keydown.enter.prevent="canConfirm && emit('confirm', true)"
          />
        </div>
      </div>

      <div class="flex items-center justify-end gap-2 px-4 py-3 border-t dbn-border dbn-elevated">
        <button type="button" class="px-3 py-1.5 rounded border dbn-border dbn-panel" @click="emit('cancel')">
          Cancel
        </button>
        <button
          type="button"
          :disabled="!canConfirm"
          class="px-4 py-1.5 rounded bg-rose-600 hover:bg-rose-500 text-white font-medium disabled:opacity-40"
          @click="emit('confirm', risk === 'destructive')"
        >
          {{ risk === "destructive" ? "Execute Destructive SQL" : "Execute on Production" }}
        </button>
      </div>
    </div>
  </AppModal>
</template>
