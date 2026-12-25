<script setup lang="ts">
import { ref } from "vue";
import type { ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import type { ConnectionConfig, ConnectionGroup, SavedQuery, SnapshotSummary, TaskKind } from "../../lib/api";
import type { PanelId, DockZone, PanelPlacement } from "../../composables/useWorkspaceLayout";
import DockPanelHost from "./DockPanelHost.vue";
import PanelHeaderActions from "./PanelHeaderActions.vue";
import DatabaseExplorerSidebar from "../../features/explorer/DatabaseExplorerSidebar.vue";
import QueriesSidebar from "../../features/query/QueriesSidebar.vue";
import NotebooksSidebar from "../../features/notebook/NotebooksSidebar.vue";
import SqlFilesSidebar from "../../features/files/SqlFilesSidebar.vue";
import ActiveConnectionsPanel from "../../features/connections/ActiveConnectionsPanel.vue";
import SnapshotsSidebar from "../../features/notebook/SnapshotsSidebar.vue";

defineProps<{
  zone: DockZone;
  orientation?: "vertical" | "horizontal";
  panels: PanelPlacement[];
  size: number;
  draggingPanelId: PanelId | null;
  groups: ConnectionGroup[];
  connections: ConnectionConfig[];
  savedQueries: SavedQuery[];
  activeConnectionId: string;
  copiedTable: { connectionId: string; database?: string; tableName: string } | null;
  activeExplorerTable: { connectionId: string; database?: string; tableName: string } | null;
  activeQueryId: string | null;
  activePageId: string | null;
}>();

const emit = defineEmits<{
  startDrag: [panelId: PanelId];
  endDrag: [];
  dropZone: [zone: DockZone];
  closePanel: [panelId: PanelId];
  cycleZone: [panelId: PanelId];
  moveToZone: [payload: { id: PanelId; zone: DockZone }];
  resize: [size: number];
  registerRef: [kind: "explorer" | "notebooks" | "sql-files" | "active-connections" | "snapshots", el: unknown];
  openDrivers: [];
  importExcel: [payload?: { connectionId: string; database?: string }];
  newConnection: [];
  editConnection: [conn: ConnectionConfig];
  duplicateConnection: [conn: ConnectionConfig];
  openTools: [payload: { kind: TaskKind; title: string; config: Record<string, unknown> }];
  openSessions: [];
  selectConnection: [connectionId: string];
  expandedChange: [payload: { conns: string[]; dbs: string[] }];
  newQuery: [payload?: { connectionId: string; database?: string; sql?: string }];
  openTable: [payload: { connectionId: string; database?: string; tableName: string }];
  openTableDetails: [payload: { connectionId: string; database?: string; tableName: string; subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl" }];
  copyTable: [payload: { connectionId: string; database?: string; tableName: string }];
  pasteTable: [payload: { targetConnectionId: string; targetDatabase?: string }];
  disconnected: [connectionId: string];
  txRolledBack: [connectionId: string];
  refresh: [];
  openQuery: [query: SavedQuery];
  deleteQuery: [id: string];
  openPage: [payload: { pageId: string; title: string; diaryMode: boolean }];
  pageDeleted: [pageId: string];
  openFile: [payload: { path: string; content: string }];
  openSnapshot: [payload: { snapshot: SnapshotSummary; tab?: "data" | "group" | "chart" | "compare" | "stats" }];
}>();

const explorerRef = ref<InstanceType<typeof DatabaseExplorerSidebar> | null>(null);
const notebooksRef = ref<InstanceType<typeof NotebooksSidebar> | null>(null);
const sqlFilesRef = ref<InstanceType<typeof SqlFilesSidebar> | null>(null);
const activeConnectionsRef = ref<InstanceType<typeof ActiveConnectionsPanel> | null>(null);
const snapshotsRef = ref<InstanceType<typeof SnapshotsSidebar> | null>(null);

const panelQuickActions: Partial<Record<PanelId, ContextMenuItem[]>> = {
  explorer: [
    { id: "new-connection", label: "New Connection", icon: "plus" },
    { id: "new-group", label: "New Connection Group", icon: "folder-plus" },
    { id: "import-excel", label: "Import Excel...", icon: "sql-files" },
    { id: "open-drivers", label: "Driver Manager", icon: "drivers" },
  ],
  queries: [{ id: "new-query", label: "New Query", icon: "plus" }],
  notebooks: [{ id: "new-notebook", label: "New Notebook", icon: "folder-plus" }],
  "sql-files": [
    { id: "new-sql-file", label: "New SQL File", icon: "plus" },
    { id: "new-sql-folder", label: "New Folder", icon: "folder-plus" },
    { id: "attach-folder", label: "Attach Folder...", icon: "link" },
    { id: "refresh-sql-files", label: "Refresh Files", icon: "refresh" },
  ],
  "active-connections": [{ id: "refresh-active-connections", label: "Refresh Active Sessions", icon: "refresh" }],
  snapshots: [{ id: "refresh-snapshots", label: "Refresh Snapshots", icon: "refresh" }],
};

function handleHeaderAction({ actionId }: { panelId: PanelId; actionId: string }) {
  if (actionId === "open-drivers") emit("openDrivers");
  else if (actionId === "import-excel") emit("importExcel");
  else if (actionId === "new-group") explorerRef.value?.toggleNewGroup();
  else if (actionId === "new-connection") emit("newConnection");
  else if (actionId === "new-query") emit("newQuery");
  else if (actionId === "new-notebook") notebooksRef.value?.toggleCreateNotebook();
  else if (actionId === "attach-folder") sqlFilesRef.value?.attachFolder();
  else if (actionId === "new-sql-folder") sqlFilesRef.value?.toggleCreate("folder");
  else if (actionId === "new-sql-file") sqlFilesRef.value?.toggleCreate("file");
  else if (actionId === "refresh-sql-files") sqlFilesRef.value?.refresh();
  else if (actionId === "refresh-active-connections") activeConnectionsRef.value?.refresh();
  else if (actionId === "refresh-snapshots") snapshotsRef.value?.refresh();
}
</script>

<template>
  <DockPanelHost
    :zone="zone"
    :orientation="orientation"
    :panels="panels"
    :size="size"
    :dragging-panel-id="draggingPanelId"
    :panel-quick-actions="panelQuickActions"
    @start-drag="emit('startDrag', $event)"
    @end-drag="emit('endDrag')"
    @drop-zone="emit('dropZone', $event)"
    @close-panel="emit('closePanel', $event)"
    @cycle-zone="emit('cycleZone', $event)"
    @move-to-zone="emit('moveToZone', $event)"
    @header-action="handleHeaderAction"
    @resize="emit('resize', $event)"
  >
    <template #actions="{ panelId }">
      <PanelHeaderActions
        :panel-id="panelId"
        @open-drivers="emit('openDrivers')"
        @import-excel="emit('importExcel')"
        @new-group="explorerRef?.toggleNewGroup()"
        @new-connection="emit('newConnection')"
        @new-query="emit('newQuery')"
        @new-notebook="notebooksRef?.toggleCreateNotebook()"
        @attach-folder="sqlFilesRef?.attachFolder()"
        @new-sql-folder="sqlFilesRef?.toggleCreate('folder')"
        @new-sql-file="sqlFilesRef?.toggleCreate('file')"
        @refresh-sql-files="sqlFilesRef?.refresh()"
        @refresh-active-connections="activeConnectionsRef?.refresh()"
        @refresh-snapshots="snapshotsRef?.refresh()"
      />
    </template>

    <template #default="{ panelId }">
      <DatabaseExplorerSidebar
        v-if="panelId === 'explorer'"
        :ref="(el) => { explorerRef = el as any; if (el) emit('registerRef', 'explorer', el); }"
        :groups="groups"
        :connections="connections"
        :active-connection-id="activeConnectionId"
        :copied-table="copiedTable"
        :active-table="activeExplorerTable"
        @expanded-change="emit('expandedChange', $event)"
        @open-sessions="emit('openSessions')"
        @select-connection="emit('selectConnection', $event)"
        @new-connection="emit('newConnection')"
        @edit-connection="emit('editConnection', $event)"
        @duplicate-connection="emit('duplicateConnection', $event)"
        @open-tools="emit('openTools', $event)"
        @open-drivers="emit('openDrivers')"
        @import-excel="emit('importExcel', $event)"
        @new-query="emit('newQuery', $event)"
        @open-table="emit('openTable', $event)"
        @open-table-details="emit('openTableDetails', $event)"
        @copy-table="emit('copyTable', $event)"
        @paste-table="emit('pasteTable', $event)"
        @disconnected="emit('disconnected', $event)"
        @refresh="emit('refresh')"
      />
      <QueriesSidebar
        v-else-if="panelId === 'queries'"
        :queries="savedQueries"
        :connections="connections"
        :active-query-id="activeQueryId"
        @open-query="emit('openQuery', $event)"
        @new-query="emit('newQuery')"
        @delete-query="emit('deleteQuery', $event)"
      />
      <NotebooksSidebar
        v-else-if="panelId === 'notebooks'"
        :ref="(el) => { notebooksRef = el as any; if (el) emit('registerRef', 'notebooks', el); }"
        :connections="connections"
        :active-page-id="activePageId"
        @open-page="emit('openPage', $event)"
        @page-deleted="emit('pageDeleted', $event)"
      />
      <SqlFilesSidebar
        v-else-if="panelId === 'sql-files'"
        :ref="(el) => { sqlFilesRef = el as any; if (el) emit('registerRef', 'sql-files', el); }"
        @open-file="emit('openFile', $event)"
      />
      <ActiveConnectionsPanel
        v-else-if="panelId === 'active-connections'"
        :ref="(el) => { activeConnectionsRef = el as any; if (el) emit('registerRef', 'active-connections', el); }"
        @disconnected="emit('disconnected', $event)"
        @tx-rolled-back="emit('txRolledBack', $event)"
      />
      <SnapshotsSidebar
        v-else-if="panelId === 'snapshots'"
        :ref="(el) => { snapshotsRef = el as any; if (el) emit('registerRef', 'snapshots', el); }"
        @open-snapshot="emit('openSnapshot', $event)"
      />
    </template>
  </DockPanelHost>
</template>
