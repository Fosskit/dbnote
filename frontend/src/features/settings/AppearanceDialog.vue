<script setup lang="ts">
import { Check, Moon, Sun, X } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import AppModal from "@/components/ui/AppModal.vue";
import AppSelect from "@/components/ui/AppSelect.vue";
import { useTheme } from "@/composables/useTheme";

defineProps<{ open: boolean }>();
const emit = defineEmits<{ (e: "update:open", value: boolean): void }>();

const {
  themeMode,
  grayScale,
  accentColor,
  iconTheme,
  radiusPreset,
  khmerFont,
  generalFont,
  consoleFont,
  GRAY_SCALES,
  ACCENT_COLORS,
  ICON_THEMES,
  RADIUS_PRESETS,
  KHMER_FONT_OPTIONS,
  GENERAL_FONT_OPTIONS,
  CONSOLE_FONT_OPTIONS,
} = useTheme();
</script>

<template>
  <AppModal :open="open" aria-label="Appearance settings" @close="emit('update:open', false)">
    <div class="w-full max-w-lg rounded-lg border dbn-elevated shadow-2xl overflow-hidden">
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border">
        <div class="flex items-center gap-2 text-sm font-semibold">
          <AppIcon name="palette" />
          <span>Appearance</span>
        </div>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('update:open', false)">
          <X class="w-4 h-4" />
        </button>
      </div>

      <div class="p-4 space-y-4 text-xs max-h-[80vh] overflow-y-auto">
        <!-- Light / Dark Mode -->
        <div class="space-y-1.5">
          <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Mode</div>
          <div class="grid grid-cols-2 gap-2">
            <button
              type="button"
              class="flex items-center justify-center gap-2 rounded-md border py-2 font-medium transition-colors"
              :class="themeMode === 'dark' ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              @click="themeMode = 'dark'"
            >
              <Moon class="w-3.5 h-3.5" /> Dark
            </button>
            <button
              type="button"
              class="flex items-center justify-center gap-2 rounded-md border py-2 font-medium transition-colors"
              :class="themeMode === 'light' ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              @click="themeMode = 'light'"
            >
              <Sun class="w-3.5 h-3.5" /> Light
            </button>
          </div>
        </div>

        <!-- Gray Scale -->
        <div class="space-y-1.5">
          <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Base Gray</div>
          <div class="grid grid-cols-4 gap-2">
            <button
              v-for="gray in GRAY_SCALES"
              :key="gray.id"
              type="button"
              class="flex items-center justify-between rounded-md border px-2.5 py-2 transition-colors"
              :class="grayScale === gray.id ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              @click="grayScale = gray.id"
            >
              <span class="flex items-center gap-1.5">
                <span
                  class="w-3 h-3 rounded-full border border-black/30"
                  :style="{ backgroundColor: themeMode === 'dark' ? gray.darkPreview : gray.lightPreview }"
                />
                <span>{{ gray.label }}</span>
              </span>
              <Check v-if="grayScale === gray.id" class="w-3 h-3" />
            </button>
          </div>
        </div>

        <!-- Accent Color -->
        <div class="space-y-1.5">
          <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Accent Color</div>
          <div class="grid grid-cols-3 gap-2">
            <button
              v-for="acc in ACCENT_COLORS"
              :key="acc.id"
              type="button"
              class="flex items-center justify-between rounded-md border px-2.5 py-2 transition-colors"
              :class="accentColor === acc.id ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              @click="accentColor = acc.id"
            >
              <span class="flex items-center gap-2">
                <span class="w-3 h-3 rounded-full" :style="{ backgroundColor: acc.hex }" />
                <span>{{ acc.label }}</span>
              </span>
              <Check v-if="accentColor === acc.id" class="w-3 h-3" />
            </button>
          </div>
        </div>

        <!-- Icon Sets -->
        <div class="space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Icon Set</div>
            <span class="text-[10px] dbn-muted">Lucide is bundled offline; alternate icon sets load on demand.</span>
          </div>
          <div class="space-y-2">
            <button
              v-for="set in ICON_THEMES"
              :key="set.id"
              type="button"
              class="w-full flex items-center justify-between rounded-md border p-2.5 text-left transition-colors"
              :class="iconTheme === set.id ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              @click="iconTheme = set.id"
            >
              <div>
                <div class="font-medium">{{ set.label }}</div>
                <div class="text-[11px] dbn-muted">{{ set.description }}</div>
              </div>
              <div class="flex items-center gap-2">
                <AppIcon name="database" :force-set="set.id" />
                <AppIcon name="table" :force-set="set.id" />
                <AppIcon name="notebook" :force-set="set.id" />
                <AppIcon name="query" :force-set="set.id" />
                <AppIcon name="folder" :force-set="set.id" />
                <Check v-if="iconTheme === set.id" class="w-3.5 h-3.5 ml-1" />
              </div>
            </button>
          </div>
        </div>

        <!-- Corner Radius -->
        <div class="space-y-1.5">
          <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Corner Radius (Panels &amp; Buttons)</div>
          <div class="grid grid-cols-4 gap-2">
            <button
              v-for="rad in RADIUS_PRESETS"
              :key="rad.id"
              type="button"
              class="flex items-center justify-between border px-2.5 py-2 transition-colors"
              :class="radiusPreset === rad.id ? 'dbn-accent-active' : 'dbn-border hover:opacity-90'"
              :style="{ borderRadius: rad.control }"
              @click="radiusPreset = rad.id"
            >
              <span class="flex items-center gap-1.5">
                <span
                  class="w-3.5 h-3.5 border dbn-border dbn-panel inline-block"
                  :style="{ borderRadius: rad.panel }"
                />
                <span>{{ rad.label }}</span>
              </span>
              <Check v-if="radiusPreset === rad.id" class="w-3 h-3" />
            </button>
          </div>
        </div>

        <!-- Typography / Fonts -->
        <div class="space-y-2 pt-1 border-t dbn-border">
          <div class="font-semibold uppercase tracking-wide dbn-muted text-[11px]">Fonts</div>
          <div class="grid grid-cols-1 gap-2">
            <div class="space-y-1">
              <label class="text-[11px] dbn-muted">Khmer Unicode Font (U+1780–U+17FF)</label>
              <AppSelect v-model="khmerFont" :options="KHMER_FONT_OPTIONS" />
            </div>
            <div class="space-y-1">
              <label class="text-[11px] dbn-muted">General Text Font</label>
              <AppSelect v-model="generalFont" :options="GENERAL_FONT_OPTIONS" />
            </div>
            <div class="space-y-1">
              <label class="text-[11px] dbn-muted">Console &amp; SQL Editor Font</label>
              <AppSelect v-model="consoleFont" :options="CONSOLE_FONT_OPTIONS" />
            </div>
          </div>
        </div>
      </div>
    </div>
  </AppModal>
</template>
