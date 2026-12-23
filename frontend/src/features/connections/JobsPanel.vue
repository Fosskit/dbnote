<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { CheckCircle2, Loader2, Square, Trash2, XCircle } from "lucide-vue-next";
import { api, type BackgroundJob } from "@/lib/api";

const jobs = ref<BackgroundJob[]>([]);
const loading = ref(false);
let timer: ReturnType<typeof setInterval> | null = null;

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  try {
    jobs.value = await api.listJobs();
  } catch {
    // ignore transient poll errors
  } finally {
    loading.value = false;
  }
}

async function cancelJob(id: string) {
  await api.cancelJob(id).catch(() => undefined);
  await refresh();
}

async function clearFinished() {
  await api.clearFinishedJobs().catch(() => undefined);
  await refresh();
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

onMounted(() => {
  void refresh();
  timer = setInterval(() => {
    void refresh();
  }, 1500);
});

onBeforeUnmount(() => {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
});

defineExpose({ refresh, clearFinished });
</script>

<template>
  <div class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <div class="px-2.5 py-1.5 border-b dbn-border dbn-elevated flex items-center justify-between flex-shrink-0">
      <span class="font-medium">
        {{ jobs.filter((j) => j.status === "running").length }} running · {{ jobs.length }} total
      </span>
      <button
        type="button"
        class="px-2 py-0.5 rounded border dbn-border dbn-panel text-[11px] inline-flex items-center gap-1 hover:opacity-90"
        @click="clearFinished"
      >
        <Trash2 class="w-3 h-3" /> Clear Finished
      </button>
    </div>

    <div class="flex-1 overflow-y-auto p-2 space-y-2">
      <div v-if="jobs.length === 0" class="p-4 text-center dbn-muted">
        No transfers, imports, or queries recorded yet.
      </div>

      <div
        v-for="job in jobs"
        :key="job.id"
        class="p-2.5 rounded-lg border dbn-border dbn-elevated space-y-1.5"
      >
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2 min-w-0">
            <Loader2 v-if="job.status === 'running'" class="w-3.5 h-3.5 text-sky-400 animate-spin flex-shrink-0" />
            <CheckCircle2 v-else-if="job.status === 'completed'" class="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />
            <XCircle v-else class="w-3.5 h-3.5 text-rose-400 flex-shrink-0" />
            <span class="px-1.5 py-0.5 rounded border dbn-border text-[9px] uppercase font-mono flex-shrink-0">
              {{ job.kind.replace("_", " ") }}
            </span>
            <span class="font-medium truncate">{{ job.title }}</span>
          </div>

          <div class="flex items-center gap-2 flex-shrink-0">
            <span class="text-[10px] font-mono dbn-muted">{{ formatDuration(job.durationMs) }}</span>
            <button
              v-if="job.status === 'running'"
              type="button"
              class="px-2 py-0.5 rounded bg-rose-600/85 hover:bg-rose-500 text-white text-[10px] inline-flex items-center gap-1"
              @click="cancelJob(job.id)"
            >
              <Square class="w-2.5 h-2.5 fill-current" /> Cancel
            </button>
          </div>
        </div>

        <!-- Progress Bar -->
        <div class="w-full h-1.5 rounded-full bg-black/25 overflow-hidden">
          <div
            class="h-full transition-all duration-200"
            :class="
              job.status === 'failed' || job.status === 'cancelled'
                ? 'bg-rose-500'
                : job.status === 'completed'
                  ? 'bg-emerald-500'
                  : 'bg-sky-500'
            "
            :style="{
              width: job.progress >= 0 ? `${job.progress}%` : '45%',
            }"
          />
        </div>

        <div class="flex items-center justify-between text-[11px] dbn-muted">
          <span class="truncate">{{ job.detail || job.status }}</span>
          <span v-if="job.totalRows > 0" class="font-mono flex-shrink-0 ml-2">
            {{ job.processedRows.toLocaleString() }} / {{ job.totalRows.toLocaleString() }} rows
            <template v-if="job.progress >= 0"> ({{ job.progress }}%)</template>
          </span>
        </div>
      </div>
    </div>
  </div>
</template>
