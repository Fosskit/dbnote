<script setup lang="ts">
import { ref } from "vue";
import type { ConnectionConfig, ConnectionGroup, SavedQuery, SnapshotSummary } from "../../lib/api";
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
  resize: [size: number];
  registerRef: [kind: "explorer" | "notebooks" | "sql-files" | "active-connections" | "snapshots", el: unknown];
  openDrivers: [];
  importExcel: [payload?: { connectionId: string; database?: string }];
  newConnection: [];
  editConnection: [conn: ConnectionConfig];
  selectConnection: [connectionId: string];
  expandedChange: [payload: { conns: string[]; dbs: string[] }];
  newQuery: [payload?: { connectionId: string; database?: string }];
  openTable: [payload: { connectionId: string; database?: string; tableName: string }];
  openTableDetails: [payload: { connectionId: string; database?: string; tableName: string; subTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl" }];
  copyTable: [payload: { connectionId: string; database?: string; tableName: string }];
  pasteTable: [payload: { targetConnectionId: string; targetDatabase?: string }];
  refresh: [];
  openQuery: [query: SavedQuery];
  deleteQuery: [id: string];
  openPage: [payload: { pageId: string; title: string; diaryMode: boolean }];
  pageDeleted: [pageId: string];
  openFile: [payload: { path: string; content: string }];
  openSnapshot: [payload: { snapshot: SnapshotSummary; subTab?: "data" | "group" | "chart" | "compare" | "stats" }];
}>();

const explorerRef = ref<InstanceType<typeof DatabaseExplorerSidebar> | null>(null);
const notebooksRef = ref<InstanceType<typeof NotebooksSidebar> | null>(null);
const sqlFilesRef = ref<InstanceType<typeof SqlFilesSidebar> | null>(null);
const activeConnectionsRef = ref<InstanceType<typeof ActiveConnectionsPanel> | null>(null);
const snapshotsRef = ref<InstanceType<typeof SnapshotsSidebar> | null>(null);
</script>

<template>
  <DockPanelHost
    :zone="zone"
    :orientation="orientation"
    :panels="panels"
    :size="size"
    :dragging-panel-id="draggingPanelId"
    @start-drag="emit('startDrag', $event)"
    @end-drag="emit('endDrag')"
    @drop-zone="emit('dropZone', $event)"
    @close-panel="emit('closePanel', $event)"
    @cycle-zone="emit('cycleZone', $event)"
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
        @select-connection="emit('selectConnection', $event)"
        @new-connection="emit('newConnection')"
        @edit-connection="emit('editConnection', $event)"
        @open-drivers="emit('openDrivers')"
        @import-excel="emit('importExcel', $event)"
        @new-query="emit('newQuery', $event)"
        @open-table="emit('openTable', $event)"
        @open-table-details="emit('openTableDetails', $event)"
        @copy-table="emit('copyTable', $event)"
        @paste-table="emit('pasteTable', $event)"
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
      />
      <SnapshotsSidebar
        v-else-if="panelId === 'snapshots'"
        :ref="(el) => { snapshotsRef = el as any; if (el) emit('registerRef', 'snapshots', el); }"
        @open-snapshot="emit('openSnapshot', $event)"
      />
    </template>
  </DockPanelHost>
</template>
