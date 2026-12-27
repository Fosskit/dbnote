<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { Copy, KeyRound, Plus, RefreshCw, Shield, Table2, Trash2 } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppContextMenu, { type ContextMenuItem } from "@/components/ui/AppContextMenu.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import ProdConfirmDialog from "@/features/connections/ProdConfirmDialog.vue";
import { confirmAction } from "@/composables/useConfirm";
import { api, type TableDetails } from "@/lib/api";

const props = defineProps<{
  connectionId: string;
  connectionName?: string;
  environment?: "dev" | "staging" | "prod";
  database?: string;
  tableName: string;
  initialSubTab?: "columns" | "indexes" | "fks" | "triggers" | "ddl";
  hideHeader?: boolean;
}>();

const prodConfirm = ref<{
  open: boolean;
  payload: Parameters<typeof api.alterTable>[2] | null;
  sql: string;
  risk: "write" | "destructive";
}>({ open: false, payload: null, sql: "", risk: "write" });

const emit = defineEmits<{
  (e: "open-data"): void;
  (e: "altered"): void;
}>();

const details = ref<TableDetails | null>(null);
const loading = ref(false);
const errorMsg = ref<string | null>(null);
const lastSql = ref<string | null>(null);
const activeTab = ref<"columns" | "indexes" | "fks" | "triggers" | "ddl">(props.initialSubTab ?? "columns");

// Add Column
const newColName = ref("");
const newColType = ref("VARCHAR(255)");
const newColNullable = ref(true);
const newColDefault = ref("");

// Add Index
const newIdxName = ref("");
const newIdxCol = ref("");
const newIdxUnique = ref(false);

// Add FK
const newFkName = ref("");
const newFkCol = ref("");
const newFkRefTable = ref("");
const newFkRefCol = ref("");
const newFkOnDelete = ref("RESTRICT");

const ON_DELETE_OPTIONS: SelectOption<string>[] = [
  { value: "RESTRICT", label: "RESTRICT" },
  { value: "CASCADE", label: "CASCADE" },
  { value: "SET NULL", label: "SET NULL" },
  { value: "NO ACTION", label: "NO ACTION" },
];

async function loadDetails() {
  loading.value = true;
  errorMsg.value = null;
  try {
    details.value = await api.getTableDetails(props.connectionId, props.tableName, props.database);
    if (details.value.columns.length > 0) {
      if (!newIdxCol.value) newIdxCol.value = details.value.columns[0].name;
      if (!newFkCol.value) newFkCol.value = details.value.columns[0].name;
    }
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  } finally {
    loading.value = false;
  }
}

onMounted(() => void loadDetails());
watch(() => [props.connectionId, props.database, props.tableName], () => void loadDetails());
watch(() => props.initialSubTab, (t) => {
  if (t) activeTab.value = t;
});

async function runAlter(payload: Parameters<typeof api.alterTable>[2], skipProdPrompt = false) {
  const isDrop = payload.action.startsWith("drop_");
  if (!skipProdPrompt && props.environment === "prod") {
    prodConfirm.value = {
      open: true,
      payload,
      sql: `${payload.action.toUpperCase()} on ${props.database ? `${props.database}.` : ""}${props.tableName} (${payload.columnName || payload.indexName || payload.fkName || payload.triggerName || ""})`,
      risk: isDrop ? "destructive" : "write",
    };
    return;
  }
  if (isDrop && props.environment !== "prod") {
    const labels: Record<string, { title: string; noun: string }> = {
      drop_column: { title: "Drop Column", noun: "column" },
      drop_index: { title: "Drop Index", noun: "index" },
      drop_fk: { title: "Drop Foreign Key", noun: "foreign key" },
      drop_trigger: { title: "Drop Trigger", noun: "trigger" },
    };
    const meta = labels[payload.action] ?? { title: "Drop Object", noun: "object" };
    const targetName = payload.columnName || payload.indexName || payload.fkName || payload.triggerName || "";
    const ok = await confirmAction({
      title: meta.title,
      message: `Drop ${meta.noun} "${targetName}" from table "${props.tableName}"? This cannot be undone.`,
      confirmLabel: "Drop",
      danger: true,
    });
    if (!ok) return;
  }
  errorMsg.value = null;
  lastSql.value = null;
  try {
    const res = await api.alterTable(props.connectionId, props.tableName, {
      ...payload,
      database: props.database,
      allowDestructive: skipProdPrompt || undefined,
    });
    lastSql.value = res.sql;
    await loadDetails();
    emit("altered");
  } catch (err) {
    errorMsg.value = err instanceof Error ? err.message : String(err);
  }
}

async function addColumn() {
  if (!newColName.value.trim()) return;
  await runAlter({
    action: "add_column",
    columnName: newColName.value.trim(),
    dataType: newColType.value.trim() || "VARCHAR(255)",
    nullable: newColNullable.value,
    defaultValue: newColDefault.value.trim() || null,
  });
  newColName.value = "";
  newColDefault.value = "";
}

async function addIndex() {
  if (!newIdxName.value.trim() || !newIdxCol.value.trim()) return;
  await runAlter({
    action: "add_index",
    indexName: newIdxName.value.trim(),
    indexColumns: newIdxCol.value.split(",").map((s) => s.trim()).filter(Boolean),
    unique: newIdxUnique.value,
  });
  newIdxName.value = "";
}

async function addForeignKey() {
  if (!newFkName.value.trim() || !newFkCol.value.trim() || !newFkRefTable.value.trim() || !newFkRefCol.value.trim()) {
    return;
  }
  await runAlter({
    action: "add_fk",
    fkName: newFkName.value.trim(),
    fkColumn: newFkCol.value.trim(),
    refTable: newFkRefTable.value.trim(),
    refColumn: newFkRefCol.value.trim(),
    onDelete: newFkOnDelete.value,
  });
  newFkName.value = "";
}

function copyDdl() {
  if (details.value?.ddl) {
    void navigator.clipboard?.writeText(details.value.ddl).catch(() => undefined);
  }
}

const detailMenu = reactive<{
  open: boolean;
  x: number;
  y: number;
  kind: "col" | "idx" | "fk" | "trg" | "panel" | null;
  name: string;
  extra: string;
  items: ContextMenuItem[];
}>({ open: false, x: 0, y: 0, kind: null, name: "", extra: "", items: [] });

function openRowMenu(ev: MouseEvent, kind: "col" | "idx" | "fk" | "trg", name: string, extra = "") {
  detailMenu.kind = kind;
  detailMenu.name = name;
  detailMenu.extra = extra;
  detailMenu.x = ev.clientX;
  detailMenu.y = ev.clientY;
  if (kind === "col") {
    detailMenu.items = [
      { id: "copy-name", label: "Copy Column Name", icon: "copy" },
      { id: "copy-extra", label: "Copy Definition", icon: "copy" },
      { id: "div", label: "", divider: true },
      { id: "drop", label: "Drop Column", icon: "trash", danger: true },
    ];
  } else if (kind === "idx") {
    detailMenu.items = [
      { id: "copy-name", label: "Copy Index Name", icon: "copy" },
      { id: "div", label: "", divider: true },
      { id: "drop", label: "Drop Index", icon: "trash", danger: true },
    ];
  } else if (kind === "fk") {
    detailMenu.items = [
      { id: "copy-name", label: "Copy Constraint Name", icon: "copy" },
      { id: "div", label: "", divider: true },
      { id: "drop", label: "Drop Foreign Key", icon: "trash", danger: true },
    ];
  } else {
    detailMenu.items = [
      { id: "copy-name", label: "Copy Trigger Name", icon: "copy" },
      { id: "copy-extra", label: "Copy Trigger Statement", icon: "copy" },
      { id: "div", label: "", divider: true },
      { id: "drop", label: "Drop Trigger", icon: "trash", danger: true },
    ];
  }
  detailMenu.open = true;
}

function openPanelMenu(ev: MouseEvent) {
  detailMenu.kind = "panel";
  detailMenu.name = "";
  detailMenu.extra = "";
  detailMenu.x = ev.clientX;
  detailMenu.y = ev.clientY;
  const items: ContextMenuItem[] = [];
  if (details.value?.ddl) {
    items.push({ id: "copy-ddl", label: "Copy DDL", icon: "copy" });
  }
  items.push({ id: "refresh", label: "Refresh Details", icon: "refresh" });
  detailMenu.items = items;
  detailMenu.open = true;
}

async function onSelectDetailMenu(id: string) {
  if (id === "refresh") {
    await loadDetails();
    return;
  }
  if (id === "copy-ddl") {
    copyDdl();
    return;
  }
  if (id === "copy-name" && detailMenu.name) {
    await navigator.clipboard?.writeText(detailMenu.name).catch(() => undefined);
  } else if (id === "copy-extra" && detailMenu.extra) {
    await navigator.clipboard?.writeText(detailMenu.extra).catch(() => undefined);
  } else if (id === "drop" && detailMenu.name) {
    if (detailMenu.kind === "col") await runAlter({ action: "drop_column", columnName: detailMenu.name });
    else if (detailMenu.kind === "idx") await runAlter({ action: "drop_index", indexName: detailMenu.name });
    else if (detailMenu.kind === "fk") await runAlter({ action: "drop_fk", fkName: detailMenu.name });
    else if (detailMenu.kind === "trg") await runAlter({ action: "drop_trigger", triggerName: detailMenu.name });
  }
}
</script>

<template>
  <div class="flex flex-col h-full w-full overflow-hidden p-3 gap-3 text-xs" @contextmenu.prevent="openPanelMenu($event)">
    <!-- Top Header -->
    <div v-if="!hideHeader" class="flex items-center justify-between flex-wrap gap-2 pb-2 border-b dbn-border flex-shrink-0">
      <div class="flex items-center gap-1">
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md border font-medium"
          :class="activeTab === 'columns' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
          @click="activeTab = 'columns'"
        >
          Columns ({{ details?.columns.length ?? 0 }})
        </button>
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md border font-medium"
          :class="activeTab === 'indexes' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
          @click="activeTab = 'indexes'"
        >
          Indexes ({{ details?.indexes.length ?? 0 }})
        </button>
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md border font-medium"
          :class="activeTab === 'fks' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
          @click="activeTab = 'fks'"
        >
          Foreign Keys ({{ details?.foreignKeys.length ?? 0 }})
        </button>
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md border font-medium"
          :class="activeTab === 'triggers' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
          @click="activeTab = 'triggers'"
        >
          Triggers ({{ details?.triggers.length ?? 0 }})
        </button>
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-md border font-medium"
          :class="activeTab === 'ddl' ? 'dbn-accent-active' : 'dbn-border dbn-elevated'"
          @click="activeTab = 'ddl'"
        >
          DDL
        </button>
      </div>

      <div class="flex items-center gap-2">
        <button
          type="button"
          class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1"
          @click="emit('open-data')"
        >
          <Table2 class="w-3.5 h-3.5 dbn-text-success" /> View Data
        </button>
        <button
          type="button"
          class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1"
          @click="loadDetails"
        >
          <RefreshCw class="w-3.5 h-3.5" :class="{ 'animate-spin': loading }" /> Refresh
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="rounded border dbn-alert-error px-3 py-2 flex-shrink-0">
      {{ errorMsg }}
    </div>
    <div v-if="lastSql" class="rounded border dbn-alert-success px-3 py-1.5 font-mono text-[11px] flex-shrink-0">
      Executed: {{ lastSql }}
    </div>

    <!-- Columns Tab -->
    <div v-if="activeTab === 'columns'" class="flex-1 flex flex-col gap-2.5 overflow-hidden">
      <div class="flex items-center gap-2 flex-wrap p-2.5 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
        <input v-model="newColName" aria-label="New column name" class="w-40 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="new_column" />
        <input v-model="newColType" aria-label="New column data type" class="w-36 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="VARCHAR(255)" />
        <input v-model="newColDefault" aria-label="New column default value" class="w-32 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="Default (optional)" />
        <AppCheckbox v-model="newColNullable" label="Nullable" />
        <button type="button" class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1" @click="addColumn">
          <Plus class="w-3 h-3" /> Add Column
        </button>
      </div>

      <div class="flex-1 overflow-auto rounded-lg border dbn-border">
        <table class="w-full text-left border-collapse font-mono text-[11px]">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border">
            <tr>
              <th class="px-3 py-2">Column</th>
              <th class="px-3 py-2">Data Type</th>
              <th class="px-3 py-2">Nullable</th>
              <th class="px-3 py-2">Key</th>
              <th class="px-3 py-2">Default</th>
              <th class="px-3 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="col in details?.columns ?? []"
              :key="col.name"
              class="border-b dbn-border last:border-b-0"
              @contextmenu.prevent.stop="openRowMenu($event, 'col', col.name, `${col.name} ${col.dataType}${col.nullable ? '' : ' NOT NULL'}`)"
            >
              <td class="px-3 py-1.5 font-semibold">{{ col.name }}</td>
              <td class="px-3 py-1.5">{{ col.dataType }}</td>
              <td class="px-3 py-1.5">{{ col.nullable ? "YES" : "NO" }}</td>
              <td class="px-3 py-1.5">
                <KeyRound v-if="col.primaryKey" class="w-3.5 h-3.5 dbn-text-warning" />
              </td>
              <td class="px-3 py-1.5 dbn-muted">{{ col.defaultValue ?? "-" }}</td>
              <td class="px-3 py-1.5 text-right">
                <button
                  type="button"
                  class="p-1 dbn-muted hover:text-[var(--dbn-danger)]"
                  title="Drop Column"
                  @click="runAlter({ action: 'drop_column', columnName: col.name })"
                >
                  <Trash2 class="w-3.5 h-3.5" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Indexes Tab -->
    <div v-else-if="activeTab === 'indexes'" class="flex-1 flex flex-col gap-2.5 overflow-hidden">
      <div class="flex items-center gap-2 flex-wrap p-2.5 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
        <input v-model="newIdxName" aria-label="Index name" class="w-40 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="idx_name" />
        <input v-model="newIdxCol" aria-label="Index columns" class="w-48 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="col1, col2" />
        <AppCheckbox v-model="newIdxUnique" label="Unique" />
        <button type="button" class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1" @click="addIndex">
          <Plus class="w-3 h-3" /> Add Index
        </button>
      </div>

      <div class="flex-1 overflow-auto rounded-lg border dbn-border">
        <table class="w-full text-left border-collapse font-mono text-[11px]">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border">
            <tr>
              <th class="px-3 py-2">Index Name</th>
              <th class="px-3 py-2">Columns</th>
              <th class="px-3 py-2">Unique</th>
              <th class="px-3 py-2">Type</th>
              <th class="px-3 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="idx in details?.indexes ?? []"
              :key="idx.name"
              class="border-b dbn-border last:border-b-0"
              @contextmenu.prevent.stop="openRowMenu($event, 'idx', idx.name)"
            >
              <td class="px-3 py-1.5 font-semibold">{{ idx.name }}</td>
              <td class="px-3 py-1.5">{{ idx.columns.join(", ") }}</td>
              <td class="px-3 py-1.5">{{ idx.unique ? "YES" : "NO" }}</td>
              <td class="px-3 py-1.5 dbn-muted">{{ idx.indexType || "BTREE" }}</td>
              <td class="px-3 py-1.5 text-right">
                <button
                  type="button"
                  class="p-1 dbn-muted hover:text-[var(--dbn-danger)]"
                  title="Drop Index"
                  @click="runAlter({ action: 'drop_index', indexName: idx.name })"
                >
                  <Trash2 class="w-3.5 h-3.5" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Foreign Keys Tab -->
    <div v-else-if="activeTab === 'fks'" class="flex-1 flex flex-col gap-2.5 overflow-hidden">
      <div class="flex items-center gap-2 flex-wrap p-2.5 rounded-lg border dbn-border dbn-elevated flex-shrink-0">
        <input v-model="newFkName" aria-label="Foreign key name" class="w-36 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="fk_name" />
        <input v-model="newFkCol" aria-label="Source column" class="w-32 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="column" />
        <input v-model="newFkRefTable" aria-label="Referenced table" class="w-36 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="ref_table" />
        <input v-model="newFkRefCol" aria-label="Referenced column" class="w-28 rounded border dbn-input px-2 py-1 text-xs font-mono" placeholder="ref_col" />
        <div class="w-32"><AppSelect v-model="newFkOnDelete" :options="ON_DELETE_OPTIONS" /></div>
        <button type="button" class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1" @click="addForeignKey">
          <Plus class="w-3 h-3" /> Add FK
        </button>
      </div>

      <div class="flex-1 overflow-auto rounded-lg border dbn-border">
        <table class="w-full text-left border-collapse font-mono text-[11px]">
          <thead class="sticky top-0 dbn-elevated border-b dbn-border">
            <tr>
              <th class="px-3 py-2">Constraint</th>
              <th class="px-3 py-2">Column</th>
              <th class="px-3 py-2">References</th>
              <th class="px-3 py-2">On Update / Delete</th>
              <th class="px-3 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="fk in details?.foreignKeys ?? []"
              :key="fk.name"
              class="border-b dbn-border last:border-b-0"
              @contextmenu.prevent.stop="openRowMenu($event, 'fk', fk.name)"
            >
              <td class="px-3 py-1.5 font-semibold">{{ fk.name }}</td>
              <td class="px-3 py-1.5">{{ fk.column }}</td>
              <td class="px-3 py-1.5">{{ fk.referencedTable }}.{{ fk.referencedColumn }}</td>
              <td class="px-3 py-1.5 dbn-muted">{{ fk.onUpdate || "-" }} / {{ fk.onDelete || "-" }}</td>
              <td class="px-3 py-1.5 text-right">
                <button
                  type="button"
                  class="p-1 dbn-muted hover:text-[var(--dbn-danger)]"
                  title="Drop Foreign Key"
                  @click="runAlter({ action: 'drop_fk', fkName: fk.name })"
                >
                  <Trash2 class="w-3.5 h-3.5" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Triggers Tab -->
    <div v-else-if="activeTab === 'triggers'" class="flex-1 overflow-auto rounded-lg border dbn-border">
      <div v-if="(details?.triggers.length ?? 0) === 0" class="p-6 text-center dbn-muted">
        No triggers on this table.
      </div>
      <table v-else class="w-full text-left border-collapse font-mono text-[11px]">
        <thead class="sticky top-0 dbn-elevated border-b dbn-border">
          <tr>
            <th class="px-3 py-2">Trigger</th>
            <th class="px-3 py-2">Timing / Event</th>
            <th class="px-3 py-2">Statement</th>
            <th class="px-3 py-2 text-right">Action</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="trg in details?.triggers ?? []"
            :key="trg.name"
            class="border-b dbn-border last:border-b-0"
            @contextmenu.prevent.stop="openRowMenu($event, 'trg', trg.name, trg.statement)"
          >
            <td class="px-3 py-1.5 font-semibold">{{ trg.name }}</td>
            <td class="px-3 py-1.5">{{ trg.timing }} {{ trg.event }}</td>
            <td class="px-3 py-1.5 max-w-[360px] truncate">{{ trg.statement }}</td>
            <td class="px-3 py-1.5 text-right">
              <button
                type="button"
                class="p-1 dbn-muted hover:text-[var(--dbn-danger)]"
                title="Drop Trigger"
                @click="runAlter({ action: 'drop_trigger', triggerName: trg.name })"
              >
                <Trash2 class="w-3.5 h-3.5" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- DDL Tab -->
    <div v-else class="flex-1 flex flex-col gap-2 overflow-hidden">
      <div class="flex items-center justify-between flex-shrink-0">
        <span class="dbn-muted inline-flex items-center gap-1"><Shield class="w-3.5 h-3.5" /> Table DDL</span>
        <button type="button" class="px-2.5 py-1 rounded border dbn-border dbn-elevated inline-flex items-center gap-1" @click="copyDdl">
          <Copy class="w-3 h-3" /> Copy DDL
        </button>
      </div>
      <pre class="flex-1 overflow-auto p-3 rounded-lg border dbn-border dbn-panel font-mono text-xs whitespace-pre-wrap">{{ details?.ddl || "No DDL available." }}</pre>
    </div>

    <ProdConfirmDialog
      :open="prodConfirm.open"
      :connection-name="connectionName || 'Production'"
      :database="database"
      :sql="prodConfirm.sql"
      :risk="prodConfirm.risk"
      @cancel="prodConfirm.open = false"
      @confirm="
        () => {
          const p = prodConfirm.payload;
          prodConfirm.open = false;
          if (p) void runAlter(p, true);
        }
      "
    />

    <AppContextMenu
      :open="detailMenu.open"
      :x="detailMenu.x"
      :y="detailMenu.y"
      :items="detailMenu.items"
      @close="detailMenu.open = false"
      @select="onSelectDetailMenu"
    />
  </div>
</template>
