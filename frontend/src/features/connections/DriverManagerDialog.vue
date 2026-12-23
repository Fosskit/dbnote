<script setup lang="ts">
import { ref, watch } from "vue";
import { CheckCircle2, Download, RefreshCw, X } from "lucide-vue-next";
import { api, type DriverKind, type DriverStatus } from "@/lib/api";

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "update:open", value: boolean): void }>();

const drivers = ref<DriverStatus[]>([]);
const manifestUrl = ref("");
const loading = ref(false);
const installingId = ref<DriverKind | null>(null);
const error = ref<string | null>(null);

async function load() {
  loading.value = true;
  error.value = null;
  try {
    const [list, manifest] = await Promise.all([api.listDrivers(), api.getDriverManifest()]);
    drivers.value = list;
    manifestUrl.value = manifest.manifestUrl ?? "";
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen) void load();
  },
  { immediate: true },
);

async function handleRefreshManifest() {
  if (!manifestUrl.value.trim()) return;
  loading.value = true;
  error.value = null;
  try {
    await api.refreshDriverManifest(manifestUrl.value.trim());
    drivers.value = await api.listDrivers();
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

async function handleInstall(driverId: DriverKind) {
  installingId.value = driverId;
  error.value = null;
  try {
    await api.installDriver(driverId);
    drivers.value = await api.listDrivers();
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    installingId.value = null;
  }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
    <div class="w-full max-w-2xl rounded-lg border dbn-elevated shadow-xl">
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border">
        <h2 class="text-sm font-semibold">Driver Manager (Dynamic Download)</h2>
        <button type="button" class="dbn-muted hover:opacity-80" @click="emit('update:open', false)">
          <X class="w-4 h-4" />
        </button>
      </div>

      <div class="p-4 space-y-3 text-xs">
        <div class="flex items-center gap-2">
          <input
            v-model="manifestUrl"
            class="flex-1 rounded border dbn-input px-2.5 py-1.5 font-mono"
            placeholder="Optional dynamic driver manifest URL (https://.../manifest.json)"
          />
          <button
            type="button"
            class="px-3 py-1.5 rounded border dbn-border inline-flex items-center gap-1.5"
            :disabled="loading || !manifestUrl.trim()"
            @click="handleRefreshManifest"
          >
            <RefreshCw class="w-3.5 h-3.5" />
            Sync Manifest
          </button>
        </div>

        <div v-if="error" class="rounded border border-red-800 bg-red-950/50 px-3 py-2 text-red-300">
          {{ error }}
        </div>

        <div class="border dbn-border rounded divide-y dbn-border max-h-80 overflow-y-auto dbn-panel">
          <div v-for="drv in drivers" :key="drv.id" class="flex items-center justify-between px-3 py-2.5">
            <div>
              <div class="font-medium flex items-center gap-2">
                <span>{{ drv.name }}</span>
                <span class="text-[11px] font-mono dbn-muted">{{ drv.packageName }}</span>
                <span v-if="drv.version" class="text-[11px] text-emerald-500">v{{ drv.version }}</span>
              </div>
              <div v-if="drv.downloadUrl" class="text-[11px] dbn-muted truncate max-w-md">
                {{ drv.downloadUrl }}
              </div>
            </div>
            <div>
              <span
                v-if="drv.installed"
                class="inline-flex items-center gap-1 text-emerald-500 font-medium px-2 py-1"
              >
                <CheckCircle2 class="w-3.5 h-3.5" />
                Installed
              </span>
              <button
                v-else
                type="button"
                class="px-2.5 py-1 rounded dbn-accent-btn font-medium inline-flex items-center gap-1 disabled:opacity-50"
                :disabled="installingId === drv.id"
                @click="handleInstall(drv.id)"
              >
                <Download class="w-3.5 h-3.5" />
                {{ installingId === drv.id ? "Installing..." : "Install" }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
