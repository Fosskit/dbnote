<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowUpCircle, CheckCircle2, Download, ExternalLink, Loader2, RefreshCw, X } from "lucide-vue-next";
import AppModal from "@/components/ui/AppModal.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import { api, type SystemVersionInfo, type UpdateCheckResult } from "@/lib/api";

const props = defineProps<{
  open: boolean;
  systemInfo: SystemVersionInfo | null;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "update-found", res: UpdateCheckResult): void;
}>();

const channel = ref<"beta" | "stable">(
  (localStorage.getItem("dbnote.updateChannel") as "beta" | "stable") || "beta",
);
const checking = ref(false);
const downloading = ref(false);
const applying = ref(false);
const checkResult = ref<UpdateCheckResult | null>(null);
const downloadedPath = ref<string | null>(null);
const errorMsg = ref<string | null>(null);
const statusMsg = ref<string | null>(null);

const channelOptions: SelectOption<"beta" | "stable">[] = [
  { value: "beta", label: "Beta Channel (Pre-releases + Stable)" },
  { value: "stable", label: "Stable Channel Only" },
];

const currentVersion = computed(() => props.systemInfo?.version || "0.2.0-beta.1");

async function checkUpdates() {
  checking.value = true;
  errorMsg.value = null;
  statusMsg.value = null;
  downloadedPath.value = null;
  localStorage.setItem("dbnote.updateChannel", channel.value);
  try {
    const res = await api.checkForUpdate(channel.value);
    checkResult.value = res;
    if (res.updateAvailable) {
      emit("update-found", res);
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    checking.value = false;
  }
}

async function downloadAndInstall() {
  if (!checkResult.value?.downloadUrl || !checkResult.value.assetName) return;
  downloading.value = true;
  errorMsg.value = null;
  statusMsg.value = "Downloading update...";
  try {
    const dl = await api.downloadUpdate({
      downloadUrl: checkResult.value.downloadUrl,
      assetName: checkResult.value.assetName,
      sha256: checkResult.value.sha256,
    });
    downloadedPath.value = dl.installerPath;
    statusMsg.value = "Download verified. Ready to install.";
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
    statusMsg.value = null;
  } finally {
    downloading.value = false;
  }
}

async function applyNow() {
  if (!downloadedPath.value) return;
  applying.value = true;
  errorMsg.value = null;
  try {
    const res = await api.applyUpdate(downloadedPath.value);
    statusMsg.value = res.message;
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    applying.value = false;
  }
}

watch(
  () => props.open,
  (isOpen) => {
    if (isOpen && !checkResult.value) {
      void checkUpdates();
    }
  },
);
</script>

<template>
  <AppModal :open="open" aria-label="DBNote updates and info" @close="emit('close')">
    <div class="w-full max-w-lg rounded-xl border dbn-border dbn-panel shadow-2xl overflow-hidden text-xs">
      <header class="px-4 py-3 border-b dbn-border dbn-elevated flex items-center justify-between">
        <div class="flex items-center gap-2 font-semibold text-sm">
          <ArrowUpCircle class="w-4 h-4 text-sky-400" />
          <span>DBNote Updates &amp; Info</span>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </header>

      <div class="p-4 space-y-3">
        <div class="grid grid-cols-2 gap-3 p-3 rounded-lg border dbn-border dbn-elevated">
          <div>
            <div class="text-[10px] dbn-muted uppercase">Current Version</div>
            <div class="font-mono font-semibold text-sm">v{{ currentVersion }}</div>
          </div>
          <div>
            <div class="text-[10px] dbn-muted uppercase">Platform / Mode</div>
            <div class="font-mono">{{ systemInfo?.platform || "windows" }} ({{ systemInfo?.frozen ? "Installed" : "Dev" }})</div>
          </div>
          <div class="col-span-2">
            <div class="text-[10px] dbn-muted uppercase">Data Directory</div>
            <div class="font-mono text-[11px] truncate" :title="systemInfo?.dataDir">{{ systemInfo?.dataDir || ".dbnote-data" }}</div>
          </div>
        </div>

        <div class="flex items-center gap-2">
          <div class="flex-1">
            <AppSelect v-model="channel" :options="channelOptions" @change="checkUpdates" />
          </div>
          <button
            type="button"
            :disabled="checking"
            class="px-3 py-1.5 rounded border dbn-border dbn-elevated inline-flex items-center gap-1.5 hover:opacity-90 disabled:opacity-50"
            @click="checkUpdates"
          >
            <Loader2 v-if="checking" class="w-3.5 h-3.5 animate-spin" />
            <RefreshCw v-else class="w-3.5 h-3.5" />
            Check Now
          </button>
        </div>

        <div v-if="errorMsg" class="rounded border dbn-alert-error px-3 py-2">
          {{ errorMsg }}
        </div>
        <div v-else-if="statusMsg" class="rounded border dbn-alert-success px-3 py-2">
          {{ statusMsg }}
        </div>

        <div v-if="checkResult" class="rounded-lg border dbn-border dbn-elevated p-3 space-y-2">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1.5 font-semibold">
              <ArrowUpCircle v-if="checkResult.updateAvailable" class="w-4 h-4 text-sky-400" />
              <CheckCircle2 v-else class="w-4 h-4 dbn-text-success" />
              <span>
                {{
                  checkResult.updateAvailable
                    ? `Update Available: v${checkResult.latestVersion}`
                    : `You are up to date (v${checkResult.latestVersion})`
                }}
              </span>
            </div>
            <a
              :href="checkResult.htmlUrl"
              target="_blank"
              rel="noreferrer"
              class="inline-flex items-center gap-1 text-[11px] dbn-muted hover:opacity-100"
            >
              Releases <ExternalLink class="w-3 h-3" />
            </a>
          </div>

          <pre
            v-if="checkResult.releaseNotes"
            class="max-h-36 overflow-y-auto whitespace-pre-wrap text-[11px] dbn-muted p-2 rounded border dbn-border dbn-panel font-mono"
          >{{ checkResult.releaseNotes }}</pre>

          <div v-if="checkResult.updateAvailable" class="flex items-center justify-end gap-2 pt-1">
            <button
              v-if="!downloadedPath && checkResult.downloadUrl"
              type="button"
              :disabled="downloading"
              class="px-3 py-1.5 rounded dbn-accent-btn font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
              @click="downloadAndInstall"
            >
              <Loader2 v-if="downloading" class="w-3.5 h-3.5 animate-spin" />
              <Download v-else class="w-3.5 h-3.5" />
              Download Update
            </button>
            <button
              v-if="downloadedPath"
              type="button"
              :disabled="applying"
              class="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
              @click="applyNow"
            >
              <Loader2 v-if="applying" class="w-3.5 h-3.5 animate-spin" />
              Install &amp; Restart
            </button>
          </div>
        </div>
      </div>
    </div>
  </AppModal>
</template>
