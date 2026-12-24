<script setup lang="ts">
import { computed } from "vue";
import { Clock } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import type { AutoExecuteConfig, ScheduleType } from "@/lib/api";

const props = defineProps<{
  modelValue: AutoExecuteConfig;
  label?: string;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", val: AutoExecuteConfig): void;
}>();

const cfg = computed(() => props.modelValue);

function patch(partial: Partial<AutoExecuteConfig>) {
  emit("update:modelValue", {
    ...cfg.value,
    ...partial,
  });
}

const scheduleOptions: SelectOption<ScheduleType>[] = [
  { value: "manual", label: "Manual Only" },
  { value: "interval", label: "Every N Minutes" },
  { value: "daily", label: "Daily (At Time)" },
  { value: "weekly", label: "Weekly (Days of Week)" },
  { value: "monthly", label: "Monthly (Days of Month)" },
  { value: "cron", label: "Custom Cron Expression" },
  { value: "startup", label: "On App Startup" },
];

const WEEKDAYS = [
  { id: 1, label: "Mon" },
  { id: 2, label: "Tue" },
  { id: 3, label: "Wed" },
  { id: 4, label: "Thu" },
  { id: 5, label: "Fri" },
  { id: 6, label: "Sat" },
  { id: 0, label: "Sun" },
];

const hourOptions: SelectOption<number>[] = Array.from({ length: 24 }, (_, h) => ({
  value: h,
  label: String(h).padStart(2, "0"),
}));

const minuteOptions: SelectOption<number>[] = Array.from({ length: 60 }, (_, m) => ({
  value: m,
  label: String(m).padStart(2, "0"),
}));

function toggleWeekday(day: number) {
  const cur = new Set(cfg.value.daysOfWeek ?? []);
  if (cur.has(day)) cur.delete(day);
  else cur.add(day);
  patch({ daysOfWeek: Array.from(cur) });
}

function toggleMonthDay(day: number) {
  const cur = new Set(cfg.value.daysOfMonth ?? []);
  if (cur.has(day)) cur.delete(day);
  else cur.add(day);
  patch({ daysOfMonth: Array.from(cur).sort((a, b) => a - b) });
}

const showTimePicker = computed(
  () => cfg.value.scheduleType === "daily" || cfg.value.scheduleType === "weekly" || cfg.value.scheduleType === "monthly",
);

const summaryText = computed(() => {
  if (!cfg.value.enabled || cfg.value.scheduleType === "manual") return "Manual only";
  const hh = String(cfg.value.hour ?? 0).padStart(2, "0");
  const mm = String(cfg.value.minute ?? 0).padStart(2, "0");
  if (cfg.value.scheduleType === "startup") return "Runs on app startup";
  if (cfg.value.scheduleType === "interval") return `Every ${cfg.value.intervalMinutes || 60} min`;
  if (cfg.value.scheduleType === "daily") return `Daily at ${hh}:${mm}`;
  if (cfg.value.scheduleType === "weekly") {
    const names = WEEKDAYS.filter((w) => (cfg.value.daysOfWeek ?? []).includes(w.id)).map((w) => w.label);
    return names.length ? `${names.join(", ")} at ${hh}:${mm}` : `Select days (at ${hh}:${mm})`;
  }
  if (cfg.value.scheduleType === "monthly") {
    const days = [...(cfg.value.daysOfMonth ?? [])].sort((a, b) => a - b);
    return days.length ? `Day ${days.join(", ")} at ${hh}:${mm}` : `Select day(s) (at ${hh}:${mm})`;
  }
  return `Cron: ${cfg.value.cronExpression || "* * * * *"}`;
});
</script>

<template>
  <div class="space-y-2.5 rounded-lg border dbn-border dbn-panel p-2.5 text-xs">
    <div class="flex items-center justify-between gap-2 flex-wrap">
      <AppCheckbox
        :model-value="cfg.enabled"
        :label="label || 'Auto-execute on schedule'"
        @update:model-value="
          patch({
            enabled: $event,
            scheduleType: $event && cfg.scheduleType === 'manual' ? 'daily' : cfg.scheduleType,
          })
        "
      />
      <span class="inline-flex items-center gap-1 text-[10px] dbn-muted">
        <Clock class="w-3 h-3" /> {{ summaryText }}
      </span>
    </div>

    <div v-if="cfg.enabled" class="space-y-2.5 pt-1 border-t dbn-border">
      <div class="flex items-center gap-3 flex-wrap">
        <div class="w-52">
          <AppSelect
            :model-value="cfg.scheduleType"
            :options="scheduleOptions"
            @update:model-value="patch({ scheduleType: $event as ScheduleType })"
          />
        </div>

        <div v-if="cfg.scheduleType === 'interval'" class="flex items-center gap-1.5">
          <span class="dbn-muted">Every</span>
          <input
            :value="cfg.intervalMinutes"
            type="number"
            min="1"
            class="w-16 px-2 py-1 rounded border dbn-border dbn-input font-mono"
            @input="patch({ intervalMinutes: Math.max(1, Number(($event.target as HTMLInputElement).value) || 1) })"
          />
          <span class="dbn-muted">minutes</span>
        </div>

        <div v-if="showTimePicker" class="flex items-center gap-1.5">
          <span class="dbn-muted">At</span>
          <div class="w-16">
            <AppSelect
              :model-value="cfg.hour ?? 0"
              :options="hourOptions"
              @update:model-value="patch({ hour: Number($event) })"
            />
          </div>
          <span>:</span>
          <div class="w-16">
            <AppSelect
              :model-value="cfg.minute ?? 0"
              :options="minuteOptions"
              @update:model-value="patch({ minute: Number($event) })"
            />
          </div>
        </div>
      </div>

      <!-- Days of Week -->
      <div v-if="cfg.scheduleType === 'weekly'" class="flex items-center gap-1.5 flex-wrap">
        <span class="text-[11px] dbn-muted mr-1">Days:</span>
        <button
          v-for="w in WEEKDAYS"
          :key="w.id"
          type="button"
          class="px-2 py-1 rounded border text-[11px] transition-colors"
          :class="(cfg.daysOfWeek ?? []).includes(w.id) ? 'dbn-accent-active font-medium' : 'dbn-border dbn-elevated hover:opacity-90'"
          @click="toggleWeekday(w.id)"
        >
          {{ w.label }}
        </button>
      </div>

      <!-- Days of Month -->
      <div v-if="cfg.scheduleType === 'monthly'" class="space-y-1">
        <div class="text-[11px] dbn-muted">Days of month:</div>
        <div class="grid grid-cols-11 gap-1">
          <button
            v-for="d in 31"
            :key="d"
            type="button"
            class="py-1 rounded border text-[10px] font-mono text-center transition-colors"
            :class="(cfg.daysOfMonth ?? []).includes(d) ? 'dbn-accent-active font-semibold' : 'dbn-border dbn-elevated hover:opacity-90'"
            @click="toggleMonthDay(d)"
          >
            {{ d }}
          </button>
        </div>
      </div>

      <!-- Custom Cron Expression -->
      <div v-if="cfg.scheduleType === 'cron'" class="space-y-1">
        <input
          :value="cfg.cronExpression ?? ''"
          type="text"
          placeholder="0 2 * * 1,3,5  (min hour dom month dow)"
          class="w-full px-2.5 py-1.5 rounded border dbn-border dbn-input font-mono text-xs"
          @input="patch({ cronExpression: ($event.target as HTMLInputElement).value })"
        />
        <div class="text-[10px] dbn-muted">
          Format: <code>minute (0-59)</code> <code>hour (0-23)</code> <code>day (1-31)</code> <code>month (1-12)</code> <code>weekday (0-6, Sun=0)</code>
        </div>
      </div>
    </div>
  </div>
</template>
