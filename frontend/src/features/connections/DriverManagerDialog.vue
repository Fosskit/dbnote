<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { CheckCircle2, Download, Loader2, RefreshCw, Settings2, X } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import AppModal from "@/components/ui/AppModal.vue";
import { api, type DriverKind, type DriverStatus } from "@/lib/api";

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "update:open", value: boolean): void }>();

const drivers = ref<DriverStatus[]>([]);
const manifestUrl = ref("");
const showManifestConfig = ref(false);
const loading = ref(false);
const installingId = ref<DriverKind | null>(null);
const error = ref<string | null>(null);

const installedCount = computed(() => drivers.value.filter((d) => d.installed).length);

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
  <AppModal :open="open" aria-label="Driver manager" @close="emit('update:open', false)">
    <div class="w-full max-w-2xl dbn-panel-card border dbn-border dbn-panel shadow-2xl overflow-hidden text-xs">
      <!-- Header -->
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border dbn-elevated">
        <div class="flex items-center gap-2">
          <AppIcon name="drivers" size-class="w-4 h-4 dbn-text-info" />
          <h2 class="text-sm font-semibold">Driver Manager</h2>
          <span class="px-1.5 py-0.5 rounded border dbn-border dbn-panel text-[11px] dbn-muted">
            {{ installedCount }} / {{ drivers.length }} ready
          </span>
        </div>
        <div class="flex items-center gap-1.5">
          <button
            type="button"
            class="px-2 py-1 rounded border text-[11px] inline-flex items-center gap-1 transition-colors"
            :class="showManifestConfig ? 'dbn-accent-active' : 'dbn-border dbn-panel dbn-muted hover:opacity-100'"
            title="Configure custom driver manifest URL"
            @click="showManifestConfig = !showManifestConfig"
          >
            <Settings2 class="w-3 h-3" />
            <span>Manifest</span>
          </button>
          <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('update:open', false)">
            <X class="w-4 h-4" />
          </button>
        </div>
      </div>

      <div class="p-4 space-y-3">
        <!-- Optional Custom Manifest URL -->
        <div v-if="showManifestConfig" class="flex items-center gap-2 p-2.5 rounded-lg border dbn-border dbn-elevated">
          <input
            v-model="manifestUrl"
            class="flex-1 rounded border dbn-input px-2.5 py-1.5 font-mono"
            placeholder="Custom driver manifest URL (https://.../manifest.json)"
          />
          <button
            type="button"
            class="px-3 py-1.5 rounded border dbn-border dbn-panel inline-flex items-center gap-1.5 hover:opacity-90 disabled:opacity-50"
            :disabled="loading || !manifestUrl.trim()"
            @click="handleRefreshManifest"
          >
            <Loader2 v-if="loading" class="w-3.5 h-3.5 animate-spin" />
            <RefreshCw v-else class="w-3.5 h-3.5" />
            Sync
          </button>
        </div>

        <div v-if="error" class="rounded border dbn-alert-error px-3 py-2 break-words">
          {{ error }}
        </div>

        <!-- Driver Cards -->
        <div v-if="loading && drivers.length === 0" class="py-8 text-center dbn-muted flex items-center justify-center gap-2">
          <Loader2 class="w-4 h-4 animate-spin" /> Loading drivers...
        </div>
        <div v-else class="space-y-2 max-h-96 overflow-y-auto pr-0.5">
          <div
            v-for="drv in drivers"
            :key="drv.id"
            class="flex items-center justify-between gap-3 px-3.5 py-2.5 rounded-lg border dbn-border dbn-elevated"
          >
            <div class="min-w-0 space-y-0.5">
              <div class="font-medium flex items-center gap-2 flex-wrap">
                <span class="text-xs font-semibold">{{ drv.name }}</span>
                <span class="px-1.5 py-0.5 rounded border dbn-border dbn-panel text-[11px] font-mono dbn-muted">
                  {{ drv.packageName }}
                </span>
                <span v-if="drv.builtIn" class="px-1.5 py-0.5 rounded border dbn-border text-[11px] dbn-muted">
                  Built-in
                </span>
                <span v-if="drv.version" class="text-[11px] font-mono dbn-text-success">
                  v{{ drv.version }}
                </span>
              </div>
              <div v-if="drv.downloadUrl" class="text-[11px] font-mono dbn-muted truncate max-w-md">
                {{ drv.downloadUrl }}
              </div>
            </div>

            <div class="flex-shrink-0">
              <span
                v-if="drv.installed"
                class="inline-flex items-center gap-1 px-2.5 py-1 rounded border dbn-alert-success text-[11px] font-medium"
              >
                <CheckCircle2 class="w-3.5 h-3.5" />
                Installed
              </span>
              <button
                v-else
                type="button"
                class="px-3 py-1.5 rounded dbn-accent-btn font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
                :disabled="installingId === drv.id"
                @click="handleInstall(drv.id)"
              >
                <Loader2 v-if="installingId === drv.id" class="w-3.5 h-3.5 animate-spin" />
                <Download v-else class="w-3.5 h-3.5" />
                {{ installingId === drv.id ? "Installing..." : "Install" }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </AppModal>
</template>
