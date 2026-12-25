<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { Power, RefreshCw, ShieldAlert, Square } from "lucide-vue-next";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppIcon from "@/components/ui/AppIcon.vue";
import { markDisconnected } from "@/composables/useConnectionState";
import { api, type ActiveConnectionsSnapshot, type ActiveSessionEntry, type ConnectionPoolSummary } from "@/lib/api";

const emit = defineEmits<{
  (e: "disconnected", connectionId: string): void;
  (e: "tx-rolled-back", connectionId: string): void;
}>();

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
  } else if (session.kind === "transaction") {
    await api.rollbackTx(session.connectionId).catch(() => undefined);
    emit("tx-rolled-back", session.connectionId);
  } else {
    await disconnectConnection(session.connectionId);
  }
  await refresh();
}

async function disconnectConnection(connectionId: string) {
  await api.disconnectConnection(connectionId).catch(() => undefined);
  markDisconnected(connectionId);
  emit("disconnected", connectionId);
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

const ctxMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  conn: ConnectionPoolSummary | null;
  session: ActiveSessionEntry | null;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, conn: null, session: null, items: [] });

function openPanelMenu(ev: MouseEvent) {
  ctxMenu.conn = null;
  ctxMenu.session = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [{ id: "refresh", label: "Refresh Active Sessions", icon: "refresh" }];
  ctxMenu.open = true;
}

function openConnMenu(ev: MouseEvent, conn: ConnectionPoolSummary) {
  ctxMenu.conn = conn;
  ctxMenu.session = null;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  ctxMenu.items = [
    { id: "copy-conn-name", label: "Copy Connection Name", icon: "copy" },
    { id: "refresh", label: "Refresh Sessions", icon: "refresh" },
    { id: "div", label: "", divider: true },
    { id: "disconnect", label: "Disconnect Connection", icon: "unlink", danger: true },
  ];
  ctxMenu.open = true;
}

function openSessionMenu(ev: MouseEvent, sess: ActiveSessionEntry) {
  ctxMenu.conn = null;
  ctxMenu.session = sess;
  ctxMenu.x = ev.clientX;
  ctxMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [];
  if (sess.kind === "operation" && sess.queryId) {
    items.push({ id: "cancel-session", label: "Cancel Query", icon: "trash", danger: true });
    items.push({ id: "div-act", label: "", divider: true });
  } else if (sess.kind === "transaction") {
    items.push({ id: "cancel-session", label: "Rollback & Close Transaction", icon: "shield", danger: true });
    items.push({ id: "div-act", label: "", divider: true });
  }
  items.push({ id: "copy-conn-name", label: "Copy Connection Name", icon: "copy" });
  if (sess.database) {
    items.push({ id: "copy-db-name", label: "Copy Database Name", icon: "copy" });
  }
  items.push(
    { id: "disconnect", label: "Disconnect Connection", icon: "unlink", danger: true },
    { id: "refresh", label: "Refresh Sessions", icon: "refresh" },
  );
  ctxMenu.items = items;
  ctxMenu.open = true;
}

async function onSelectContext(id: string) {
  if (id === "refresh") {
    await refresh();
    return;
  }
  if (id === "copy-conn-name") {
    const name = ctxMenu.conn?.connectionName ?? ctxMenu.session?.connectionName;
    if (name) await navigator.clipboard?.writeText(name).catch(() => undefined);
    return;
  }
  if (id === "copy-db-name" && ctxMenu.session?.database) {
    await navigator.clipboard?.writeText(ctxMenu.session.database).catch(() => undefined);
    return;
  }
  if (id === "cancel-session" && ctxMenu.session) {
    await cancelSession(ctxMenu.session);
    return;
  }
  if (id === "disconnect") {
    const cid = ctxMenu.conn?.connectionId ?? ctxMenu.session?.connectionId;
    if (cid) await disconnectConnection(cid);
  }
}

defineExpose({ refresh });
</script>

<template>
  <div class="w-full h-full flex flex-col dbn-panel text-xs overflow-hidden">
    <!-- Pool Guard Summary Bar -->
    <div class="px-2.5 py-1.5 border-b dbn-border dbn-elevated flex items-center justify-between gap-2 flex-shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <AppIcon name="activity" size-class="w-3.5 h-3.5 dbn-text-success" />
        <span class="font-medium truncate">
          {{ snapshot.sessions.length }} active session{{ snapshot.sessions.length === 1 ? "" : "s" }}
        </span>
        <span class="text-xs dbn-muted">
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

    <div v-if="errorMsg" class="px-2.5 py-1.5 dbn-text-danger border-b dbn-border text-[11px]">
      {{ errorMsg }}
    </div>

    <div class="flex-1 overflow-auto p-2 space-y-2.5" @contextmenu.prevent="openPanelMenu($event)">
      <!-- Per-connection concurrency strip (flat, no nested card borders) -->
      <div v-if="snapshot.connections.length > 0" class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-2 border-b dbn-border">
        <div
          v-for="conn in snapshot.connections"
          :key="conn.connectionId"
          class="flex items-center gap-2.5 py-0.5"
          @contextmenu.prevent.stop="openConnMenu($event, conn)"
        >
          <AppIcon name="server" size-class="w-3.5 h-3.5 dbn-text-info" />
          <div class="min-w-0">
            <div class="font-medium truncate">{{ conn.connectionName }}</div>
            <div class="text-[11px] dbn-muted flex items-center gap-1.5">
              <span>{{ conn.driver }}</span>
              <span>·</span>
              <span>{{ conn.activeCount }} / {{ conn.maxConcurrent }} slots</span>
              <span v-if="conn.inTransaction" class="dbn-text-warning font-medium">· In Tx</span>
            </div>
          </div>
          <button
            type="button"
            class="px-2 py-0.5 rounded border dbn-alert-error hover:opacity-90 text-[11px] inline-flex items-center gap-1"
            title="Cancel running queries &amp; rollback open transaction"
            @click="disconnectConnection(conn.connectionId)"
          >
            <Power class="w-2.5 h-2.5" /> Disconnect
          </button>
        </div>
      </div>

      <!-- Active Sessions Table -->
      <div v-if="snapshot.sessions.length > 0" class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="dbn-elevated border-b dbn-border text-[11px] dbn-muted uppercase">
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
              @contextmenu.prevent.stop="openSessionMenu($event, sess)"
            >
              <td class="px-2.5 py-1.5">
                <div class="font-medium">{{ sess.connectionName }}</div>
                <div class="text-[11px] dbn-muted font-mono truncate max-w-[180px]">
                  {{ sess.host || sess.driver }}
                </div>
              </td>
              <td class="px-2.5 py-1.5 font-mono text-[11px]">
                {{ sess.database || "-" }}
              </td>
              <td class="px-2.5 py-1.5">
                <span
                  class="px-1.5 py-0.5 rounded text-[11px] font-medium inline-flex items-center gap-1"
                  :class="
                    sess.status === 'running'
                      ? 'dbn-alert-success'
                      : 'dbn-alert-warning'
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
                  class="px-2 py-0.5 rounded dbn-btn-danger text-[11px] inline-flex items-center gap-1"
                  @click="cancelSession(sess)"
                >
                  <Square class="w-2.5 h-2.5 fill-current" /> Cancel
                </button>
                <button
                  v-else-if="sess.kind === 'transaction'"
                  type="button"
                  class="px-2 py-0.5 rounded border dbn-alert-warning hover:opacity-90 text-[11px] inline-flex items-center gap-1"
                  @click="cancelSession(sess)"
                >
                  <ShieldAlert class="w-2.5 h-2.5" /> Rollback &amp; Close
                </button>
                <span v-else class="text-[11px] dbn-muted">Active</span>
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

    <AppContextMenu
      :open="ctxMenu.open"
      :x="ctxMenu.x"
      :y="ctxMenu.y"
      :items="ctxMenu.items"
      @close="ctxMenu.open = false"
      @select="onSelectContext"
    />
  </div>
</template>
