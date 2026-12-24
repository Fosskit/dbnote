<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { CheckCircle2, ChevronDown, ChevronRight, Loader2, Minimize2, PlusCircle, Square, Trash2, Wrench, XCircle } from "lucide-vue-next";
import { api, type BackgroundJob } from "@/lib/api";

const props = defineProps<{
  open: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "open-tools"): void;
  (e: "create-task", job: BackgroundJob): void;
  (e: "update:runningCount", count: number): void;
  (e: "auto-open"): void;
}>();

const jobs = ref<BackgroundJob[]>([]);
const loading = ref(false);
const expandedJobId = ref<string | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;
let prevRunningCount = 0;

const runningCount = computed(() => jobs.value.filter((j) => j.status === "running").length);

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  try {
    const next = await api.listJobs();
    jobs.value = next;
    const running = next.filter((j) => j.status === "running").length;
    emit("update:runningCount", running);
    if (running > prevRunningCount && !props.open) {
      emit("auto-open");
    }
    prevRunningCount = running;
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
  expandedJobId.value = null;
  await refresh();
}

function toggleExpand(id: string) {
  expandedJobId.value = expandedJobId.value === id ? null : id;
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function summarizeConfig(cfg: Record<string, unknown> | null | undefined): Array<{ label: string; value: string }> {
  if (!cfg) return [];
  const items: Array<{ label: string; value: string }> = [];
  if (cfg.outputPath) items.push({ label: "Output", value: String(cfg.outputPath) });
  if (cfg.strategy) items.push({ label: "Strategy", value: String(cfg.strategy) });
  if (cfg.format) items.push({ label: "Format", value: String(cfg.format).toUpperCase() });
  if (Array.isArray(cfg.tables) && cfg.tables.length > 0) {
    items.push({ label: "Tables", value: `${cfg.tables.length} (${cfg.tables.slice(0, 3).join(", ")}${cfg.tables.length > 3 ? ", ..." : ""})` });
  }
  if (Array.isArray(cfg.databases) && cfg.databases.length > 0) {
    items.push({ label: "Databases", value: `${cfg.databases.length} DB(s)` });
  }
  if (cfg.compression && cfg.compression !== "none") {
    items.push({ label: "Compression", value: String(cfg.compression).toUpperCase() });
  }
  return items;
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) void refresh();
  },
);

onMounted(() => {
  void refresh();
  timer = setInterval(() => {
    if (props.open || runningCount.value > 0) {
      void refresh();
    }
  }, 1500);
});

onBeforeUnmount(() => {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
});

defineExpose({ refresh });
</script>

<template>
  <Transition
    enter-active-class="transition duration-150 ease-out"
    enter-from-class="opacity-0 translate-y-2"
    enter-to-class="opacity-100 translate-y-0"
    leave-active-class="transition duration-100 ease-in"
    leave-from-class="opacity-100 translate-y-0"
    leave-to-class="opacity-0 translate-y-2"
  >
    <div
      v-if="open"
      class="fixed right-3 bottom-9 z-40 w-[410px] max-w-[calc(100vw-24px)] max-h-[64vh] flex flex-col rounded-xl border dbn-border dbn-panel shadow-2xl overflow-hidden text-xs"
    >
      <!-- Header -->
      <div class="px-3 py-2 border-b dbn-border dbn-elevated flex items-center justify-between gap-2 flex-shrink-0">
        <div class="flex items-center gap-2 min-w-0">
          <Loader2 v-if="runningCount > 0" class="w-3.5 h-3.5 text-sky-400 animate-spin flex-shrink-0" />
          <span class="font-semibold truncate">Progress &amp; Activity</span>
          <span
            v-if="runningCount > 0"
            class="px-1.5 py-0.5 rounded-full bg-sky-500/20 text-sky-500 text-[10px] font-medium"
          >
            {{ runningCount }} running
          </span>
        </div>

        <div class="flex items-center gap-1 flex-shrink-0">
          <button
            type="button"
            class="px-1.5 py-0.5 rounded border dbn-border dbn-panel text-[10px] inline-flex items-center gap-1 hover:opacity-90"
            title="Open Tools &amp; Tasks"
            @click="emit('open-tools')"
          >
            <Wrench class="w-3 h-3" /> Tools
          </button>
          <button
            v-if="jobs.some((j) => j.status !== 'running')"
            type="button"
            class="p-1 rounded dbn-muted hover:opacity-100"
            title="Clear Finished"
            @click="clearFinished"
          >
            <Trash2 class="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            class="p-1 rounded dbn-muted hover:opacity-100"
            title="Minimize"
            @click="emit('close')"
          >
            <Minimize2 class="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <!-- Jobs List -->
      <div class="flex-1 overflow-y-auto p-2 space-y-2">
        <div v-if="jobs.length === 0" class="py-6 px-3 text-center dbn-muted text-[11px]">
          No active or recent exports, transfers, backups, or dumps.
        </div>

        <div
          v-for="job in jobs"
          :key="job.id"
          class="rounded-lg border dbn-border dbn-elevated overflow-hidden transition-colors"
        >
          <div
            role="button"
            class="p-2.5 space-y-1.5 cursor-pointer hover:opacity-95"
            @click="toggleExpand(job.id)"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-1.5 min-w-0">
                <ChevronDown v-if="expandedJobId === job.id" class="w-3 h-3 dbn-muted flex-shrink-0" />
                <ChevronRight v-else class="w-3 h-3 dbn-muted flex-shrink-0" />
                <Loader2 v-if="job.status === 'running'" class="w-3.5 h-3.5 text-sky-500 animate-spin flex-shrink-0" />
                <CheckCircle2 v-else-if="job.status === 'completed'" class="w-3.5 h-3.5 dbn-text-success flex-shrink-0" />
                <XCircle v-else class="w-3.5 h-3.5 dbn-text-danger flex-shrink-0" />
                <span class="px-1.5 py-0.5 rounded border dbn-border text-[9px] uppercase font-mono flex-shrink-0">
                  {{ job.kind.replace("_", " ") }}
                </span>
                <span class="font-medium truncate">{{ job.title }}</span>
              </div>

              <div class="flex items-center gap-1.5 flex-shrink-0">
                <span class="text-[10px] font-mono dbn-muted">{{ formatDuration(job.durationMs) }}</span>
                <button
                  v-if="job.status === 'running'"
                  type="button"
                  class="px-1.5 py-0.5 rounded bg-rose-600/85 hover:bg-rose-500 text-white text-[10px] inline-flex items-center gap-1"
                  @click.stop="cancelJob(job.id)"
                >
                  <Square class="w-2.5 h-2.5 fill-current" />
                </button>
              </div>
            </div>

            <div class="w-full h-1.5 rounded-full bg-black/20 overflow-hidden">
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

            <div class="flex items-center justify-between text-[10px] dbn-muted gap-2">
              <span class="truncate">{{ job.detail || job.status }}</span>
              <span v-if="job.totalRows > 0" class="font-mono flex-shrink-0">
                {{ job.processedRows.toLocaleString() }} / {{ job.totalRows.toLocaleString() }}
              </span>
            </div>
          </div>

          <!-- Expanded Job Details + Create Task Action -->
          <div v-if="expandedJobId === job.id" class="px-2.5 pb-2.5 pt-2 border-t dbn-border bg-black/5 space-y-2 text-[11px]">
            <div class="break-words dbn-muted">{{ job.detail || job.status }}</div>
            <div v-if="summarizeConfig(job.taskConfig).length > 0" class="grid grid-cols-2 gap-1 text-[10px]">
              <div v-for="item in summarizeConfig(job.taskConfig)" :key="item.label" class="truncate">
                <span class="dbn-muted">{{ item.label }}:</span>
                <span class="ml-1 font-mono">{{ item.value }}</span>
              </div>
            </div>
            <div v-if="job.taskKind && job.taskConfig" class="flex justify-end pt-1">
              <button
                type="button"
                class="px-2.5 py-1 rounded dbn-accent-btn text-[11px] font-medium inline-flex items-center gap-1"
                @click.stop="emit('create-task', job)"
              >
                <PlusCircle class="w-3 h-3" /> Create Task from This
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>
