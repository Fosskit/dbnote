<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { Power, RefreshCw, ShieldAlert, Square } from "lucide-vue-next";
import AppIcon from "@/components/ui/AppIcon.vue";
import { api, type ActiveConnectionsSnapshot, type ActiveSessionEntry } from "@/lib/api";

const snapshot = ref<ActiveConnectionsSnapshot>({
  maxConcurrentPerConnection: 4,
  sessions: [],
  connections: [],
});
const loading = ref(false);
const errorMsg = ref<string | null>(null);
let pollTimer: ReturnType<typeof setInterval> | null = null;

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  errorMsg.value = null;
  try {
    snapshot.value = await api.getActiveConnections();
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

async function cancelSession(session: ActiveSessionEntry) {
  if (session.kind === "operation" && session.queryId) {
    await api.cancelQuery(session.queryId).catch(() => undefined);
  } else {
    await api.disconnectConnection(session.connectionId).catch(() => undefined);
  }
  await refresh();
}

async function disconnectConnection(connectionId: string) {
  await api.disconnectConnection(connectionId).catch(() => undefined);
  await refresh();
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  const sec = (ms / 1000).toFixed(1);
  return `${sec} s`;
}

onMounted(() => {
  void refresh();
  pollTimer = setInterval(() => {
    void refresh();
  }, 2500);
});

onBeforeUnmount(() => {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
});

defineExpose({ refresh });
</script>

<template>
  <div class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <!-- Pool Guard Summary Bar -->
    <div class="px-2.5 py-1.5 border-b dbn-border dbn-elevated flex items-center justify-between gap-2 flex-shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <AppIcon name="activity" size-class="w-3.5 h-3.5 text-emerald-400" />
        <span class="font-medium truncate">
          {{ snapshot.sessions.length }} active session{{ snapshot.sessions.length === 1 ? "" : "s" }}
        </span>
        <span class="text-[10px] dbn-muted">
          (Max {{ snapshot.maxConcurrentPerConnection }} concurrent / server)
        </span>
      </div>
      <button
        type="button"
        class="p-1 rounded dbn-muted hover:opacity-100"
        title="Refresh Active Sessions"
        @click="refresh"
      >
        <RefreshCw class="w-3 h-3" :class="{ 'animate-spin': loading }" />
      </button>
    </div>

    <div v-if="errorMsg" class="px-2.5 py-1.5 text-rose-400 border-b dbn-border text-[11px]">
      {{ errorMsg }}
    </div>

    <div class="flex-1 overflow-auto p-2 space-y-2.5">
      <!-- Per-connection concurrency cards -->
      <div v-if="snapshot.connections.length > 0" class="flex flex-wrap gap-2">
        <div
          v-for="conn in snapshot.connections"
          :key="conn.connectionId"
          class="flex items-center gap-2.5 px-2.5 py-1.5 rounded-md border dbn-border dbn-elevated"
        >
          <AppIcon name="server" size-class="w-3.5 h-3.5 text-sky-400" />
          <div class="min-w-0">
            <div class="font-medium truncate">{{ conn.connectionName }}</div>
            <div class="text-[10px] dbn-muted flex items-center gap-1.5">
              <span>{{ conn.driver }}</span>
              <span>·</span>
              <span>{{ conn.activeCount }} / {{ conn.maxConcurrent }} slots</span>
              <span v-if="conn.inTransaction" class="text-amber-400 font-medium">· In Tx</span>
            </div>
          </div>
          <button
            type="button"
            class="px-2 py-0.5 rounded border border-rose-500/40 text-rose-300 hover:bg-rose-500/10 text-[10px] inline-flex items-center gap-1"
            title="Cancel running queries &amp; rollback open transaction"
            @click="disconnectConnection(conn.connectionId)"
          >
            <Power class="w-2.5 h-2.5" /> Disconnect
          </button>
        </div>
      </div>

      <!-- Active Sessions Table -->
      <div v-if="snapshot.sessions.length > 0" class="rounded border dbn-border overflow-hidden">
        <table class="w-full text-left border-collapse">
          <thead class="dbn-elevated border-b dbn-border text-[10px] dbn-muted uppercase">
            <tr>
              <th class="px-2.5 py-1.5">Connection</th>
              <th class="px-2.5 py-1.5">Database</th>
              <th class="px-2.5 py-1.5">Status</th>
              <th class="px-2.5 py-1.5">Duration</th>
              <th class="px-2.5 py-1.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="sess in snapshot.sessions"
              :key="sess.sessionId"
              class="border-b dbn-border last:border-b-0"
            >
              <td class="px-2.5 py-1.5">
                <div class="font-medium">{{ sess.connectionName }}</div>
                <div class="text-[10px] dbn-muted font-mono truncate max-w-[180px]">
                  {{ sess.host || sess.driver }}
                </div>
              </td>
              <td class="px-2.5 py-1.5 font-mono text-[11px]">
                {{ sess.database || "-" }}
              </td>
              <td class="px-2.5 py-1.5">
                <span
                  class="px-1.5 py-0.5 rounded text-[10px] font-medium inline-flex items-center gap-1"
                  :class="
                    sess.status === 'running'
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : 'bg-amber-500/15 text-amber-300'
                  "
                >
                  {{ sess.status === "running" ? "Running" : `Manual Tx (${sess.pendingStatements})` }}
                </span>
              </td>
              <td class="px-2.5 py-1.5 font-mono text-[11px] dbn-muted">
                {{ formatDuration(sess.durationMs) }}
              </td>
              <td class="px-2.5 py-1.5 text-right">
                <button
                  v-if="sess.kind === 'operation' && sess.queryId"
                  type="button"
                  class="px-2 py-0.5 rounded bg-rose-600/80 hover:bg-rose-500 text-white text-[10px] inline-flex items-center gap-1"
                  @click="cancelSession(sess)"
                >
                  <Square class="w-2.5 h-2.5 fill-current" /> Cancel
                </button>
                <button
                  v-else-if="sess.kind === 'transaction'"
                  type="button"
                  class="px-2 py-0.5 rounded border border-amber-500/40 text-amber-300 hover:bg-amber-500/10 text-[10px] inline-flex items-center gap-1"
                  @click="cancelSession(sess)"
                >
                  <ShieldAlert class="w-2.5 h-2.5" /> Rollback &amp; Close
                </button>
                <span v-else class="text-[10px] dbn-muted">Active</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-else class="p-4 text-center dbn-muted">
        No active database sessions or open transactions. Connections are pooled &amp; capped at
        {{ snapshot.maxConcurrentPerConnection }} concurrent operations per server to prevent flooding.
      </div>
    </div>
  </div>
</template>
