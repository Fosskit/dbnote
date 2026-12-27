<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { CheckCircle2, Download, FolderPlus, Lock, PlugZap, Shield, X } from "lucide-vue-next";
import AppCheckbox from "@/components/ui/AppCheckbox.vue";
import AppModal from "@/components/ui/AppModal.vue";
import AppSelect, { type SelectOption } from "@/components/ui/AppSelect.vue";
import {
  api,
  type ConnectionConfig,
  type ConnectionGroup,
  type ConnectionTestResult,
  type DriverKind,
  type DriverStatus,
  type EnvironmentKind,
} from "@/lib/api";

const props = defineProps<{
  open: boolean;
  groups: ConnectionGroup[];
  editing?: ConnectionConfig | null;
}>();

const emit = defineEmits<{
  (e: "update:open", value: boolean): void;
  (e: "saved", conn: ConnectionConfig): void;
  (e: "group-created", group: ConnectionGroup): void;
}>();

const DEFAULT_PORTS: Record<DriverKind, number | null> = {
  sqlite: null,
  mariadb: 3306,
  mysql: 3306,
  postgres: 5432,
  sqlserver: 1433,
  clickhouse: 8123,
  redis: 6379,
};

const form = reactive<{
  id: string;
  name: string;
  driver: DriverKind;
  groupId: string;
  environment: EnvironmentKind;
  readOnly: boolean;
  databasePath: string;
  host: string;
  port: string;
  database: string;
  username: string;
  password: string;
  ssl: boolean;
  sshEnabled: boolean;
  sshHost: string;
  sshPort: string;
  sshUsername: string;
  sshAuthMethod: "password" | "key";
  sshPrivateKeyPath: string;
  sshPassword: string;
  sshPassphrase: string;
}>({
  id: "",
  name: "",
  driver: "sqlite",
  groupId: "",
  environment: "dev",
  readOnly: false,
  databasePath: ":memory:",
  host: "127.0.0.1",
  port: "",
  database: "",
  username: "",
  password: "",
  ssl: false,
  sshEnabled: false,
  sshHost: "",
  sshPort: "22",
  sshUsername: "",
  sshAuthMethod: "password",
  sshPrivateKeyPath: "",
  sshPassword: "",
  sshPassphrase: "",
});

const driverStatuses = ref<DriverStatus[]>([]);
const installingDriver = ref(false);
const showNewGroupInput = ref(false);
const newGroupName = ref("");
const creatingGroup = ref(false);
const testing = ref(false);
const testResult = ref<ConnectionTestResult | null>(null);
const saving = ref(false);
const error = ref<string | null>(null);

const selectedDriverStatus = computed(() =>
  driverStatuses.value.find((d) => d.id === form.driver) ?? null,
);

const driverOptions: SelectOption<DriverKind>[] = [
  { value: "sqlite", label: "SQLite" },
  { value: "mariadb", label: "MariaDB" },
  { value: "mysql", label: "MySQL" },
  { value: "clickhouse", label: "ClickHouse" },
  { value: "redis", label: "Redis" },
  { value: "postgres", label: "PostgreSQL", hint: "(planned)" },
  { value: "sqlserver", label: "SQL Server", hint: "(planned)" },
];

const groupOptions = computed<SelectOption<string>[]>(() => [
  { value: "", label: "Ungrouped" },
  ...props.groups.map((g) => ({ value: g.id, label: g.name })),
]);

const environmentOptions: SelectOption<EnvironmentKind>[] = [
  { value: "dev", label: "dev" },
  { value: "staging", label: "staging" },
  { value: "prod", label: "prod", hint: "(danger-guarded)" },
];

const sshAuthOptions: SelectOption<"password" | "key">[] = [
  { value: "password", label: "Password" },
  { value: "key", label: "Private Key" },
];

async function refreshDriverStatuses() {
  try {
    driverStatuses.value = await api.listDrivers();
  } catch {
    driverStatuses.value = [];
  }
}

watch(
  () => [props.open, props.editing],
  ([isOpen]) => {
    if (!isOpen) return;
    error.value = null;
    testResult.value = null;
    void refreshDriverStatuses();
    const ed = props.editing;
    if (ed) {
      form.id = ed.id;
      form.name = ed.name;
      form.driver = ed.driver;
      form.groupId = ed.groupId ?? "";
      form.environment = ed.environment;
      form.readOnly = ed.readOnly;
      form.databasePath = ed.databasePath ?? ":memory:";
      form.host = ed.host ?? "127.0.0.1";
      form.port = ed.port ? String(ed.port) : "";
      form.database = ed.database ?? "";
      form.username = ed.username ?? "";
      form.password = "";
      form.ssl = !!ed.ssl;
      form.sshEnabled = !!ed.ssh?.enabled;
      form.sshHost = ed.ssh?.host ?? "";
      form.sshPort = ed.ssh?.port ? String(ed.ssh.port) : "22";
      form.sshUsername = ed.ssh?.username ?? "";
      form.sshAuthMethod = ed.ssh?.authMethod ?? "password";
      form.sshPrivateKeyPath = ed.ssh?.privateKeyPath ?? "";
      form.sshPassword = "";
      form.sshPassphrase = "";
    } else {
      form.id = crypto.randomUUID();
      form.name = "";
      form.driver = "mariadb";
      form.groupId = "";
      form.environment = "dev";
      form.readOnly = false;
      form.databasePath = ":memory:";
      form.host = "127.0.0.1";
      form.port = "3306";
      form.database = "";
      form.username = "root";
      form.password = "";
      form.ssl = false;
      form.sshEnabled = false;
      form.sshHost = "";
      form.sshPort = "22";
      form.sshUsername = "";
      form.sshAuthMethod = "password";
      form.sshPrivateKeyPath = "";
      form.sshPassword = "";
      form.sshPassphrase = "";
    }
  },
  { immediate: true },
);

function onDriverChange() {
  testResult.value = null;
  const port = DEFAULT_PORTS[form.driver];
  form.port = port ? String(port) : "";
  if (form.driver === "clickhouse" && !form.username) form.username = "default";
  if (form.driver === "redis") {
    form.username = "";
    if (!form.database) form.database = "0";
  }
}

function buildPayload(): ConnectionConfig {
  return {
    id: form.id,
    name: form.name.trim() || `${form.driver.toUpperCase()} (${form.host || form.databasePath})`,
    driver: form.driver,
    groupId: form.groupId || null,
    environment: form.environment,
    readOnly: form.readOnly,
    databasePath: form.driver === "sqlite" ? form.databasePath || ":memory:" : null,
    host: form.driver === "sqlite" ? null : form.host || "127.0.0.1",
    port: form.driver === "sqlite" || !form.port ? null : Number(form.port),
    database: form.driver === "sqlite" ? null : form.database || null,
    username: form.driver === "sqlite" ? null : form.username || null,
    password: form.password ? form.password : null,
    ssl: form.ssl,
    sslVerify: props.editing?.sslVerify ?? true,
    visibleDatabases: props.editing?.visibleDatabases ?? null,
    ssh:
      form.driver !== "sqlite" && form.sshEnabled
        ? {
            enabled: true,
            host: form.sshHost.trim(),
            port: Number(form.sshPort) || 22,
            username: form.sshUsername.trim(),
            authMethod: form.sshAuthMethod,
            privateKeyPath: form.sshAuthMethod === "key" ? form.sshPrivateKeyPath.trim() || null : null,
            password: form.sshAuthMethod === "password" && form.sshPassword ? form.sshPassword : null,
            passphrase: form.sshAuthMethod === "key" && form.sshPassphrase ? form.sshPassphrase : null,
          }
        : null,
  };
}

async function handleInstallDriver() {
  installingDriver.value = true;
  error.value = null;
  try {
    await api.installDriver(form.driver);
    await refreshDriverStatuses();
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    installingDriver.value = false;
  }
}

function validatePorts(): string | null {
  if (form.driver === "sqlite") return null;
  const rawPort = form.port.trim();
  if (rawPort) {
    const num = Number(rawPort);
    if (!/^\d+$/.test(rawPort) || num < 1 || num > 65535) {
      return "Port must be a number between 1 and 65535.";
    }
  }
  if (form.sshEnabled) {
    const rawSshPort = form.sshPort.trim();
    if (rawSshPort) {
      const num = Number(rawSshPort);
      if (!/^\d+$/.test(rawSshPort) || num < 1 || num > 65535) {
        return "SSH Port must be a number between 1 and 65535.";
      }
    }
  }
  return null;
}

async function handleTestConnection() {
  const portErr = validatePorts();
  if (portErr) {
    error.value = portErr;
    return;
  }
  testing.value = true;
  testResult.value = null;
  error.value = null;
  try {
    testResult.value = await api.testConnection(buildPayload());
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    testing.value = false;
  }
}

async function handleCreateGroup() {
  const name = newGroupName.value.trim();
  if (!name) return;
  creatingGroup.value = true;
  error.value = null;
  try {
    const created = await api.saveGroup({
      id: crypto.randomUUID(),
      name,
      orderIndex: props.groups.length,
    });
    form.groupId = created.id;
    newGroupName.value = "";
    showNewGroupInput.value = false;
    emit("group-created", created);
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    creatingGroup.value = false;
  }
}

async function handleSave() {
  const portErr = validatePorts();
  if (portErr) {
    error.value = portErr;
    return;
  }
  saving.value = true;
  error.value = null;
  try {
    const saved = await api.saveConnection(buildPayload());
    emit("saved", saved);
    emit("update:open", false);
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppModal :open="open" aria-label="Connection configuration" @close="emit('update:open', false)">
    <div class="w-full max-w-xl max-h-[90vh] flex flex-col rounded-lg border dbn-elevated shadow-xl">
      <div class="flex items-center justify-between px-4 py-3 border-b dbn-border flex-shrink-0">
        <h2 class="text-sm font-semibold">{{ editing ? "Edit Connection" : "New Connection" }}</h2>
        <button type="button" aria-label="Close" class="w-6 h-6 flex items-center justify-center rounded dbn-muted dbn-hover" @click="emit('update:open', false)">
          <X class="w-4 h-4" />
        </button>
      </div>

      <form class="p-4 space-y-3 text-xs overflow-y-auto flex-1" @submit.prevent="handleSave">
        <div class="grid grid-cols-2 gap-3">
          <label class="space-y-1">
            <span class="dbn-muted">Name</span>
            <input
              v-model="form.name"
              class="w-full rounded border dbn-input px-2.5 py-1.5"
              placeholder="Local MariaDB"
            />
          </label>
          <label class="space-y-1">
            <span class="dbn-muted">Driver</span>
            <AppSelect
              :model-value="form.driver"
              :options="driverOptions"
              @update:model-value="form.driver = $event as DriverKind"
              @change="onDriverChange"
            />
          </label>
        </div>

        <!-- Driver install status bar -->
        <div
          v-if="selectedDriverStatus"
          class="flex items-center justify-between rounded border dbn-border dbn-panel px-3 py-1.5"
        >
          <span class="dbn-muted">
            Driver package: <span class="font-mono font-medium">{{ selectedDriverStatus.packageName }}</span>
          </span>
          <span v-if="selectedDriverStatus.installed" class="inline-flex items-center gap-1 text-emerald-500 font-medium">
            <CheckCircle2 class="w-3.5 h-3.5" />
            Installed
          </span>
          <button
            v-else
            type="button"
            :disabled="installingDriver"
            class="px-2.5 py-1 rounded dbn-accent-btn inline-flex items-center gap-1 disabled:opacity-50"
            @click="handleInstallDriver"
          >
            <Download class="w-3 h-3" />
            {{ installingDriver ? "Installing..." : "Install Driver" }}
          </button>
        </div>

        <div class="grid grid-cols-2 gap-3">
          <div class="space-y-1">
            <div class="flex items-center justify-between">
              <span class="dbn-muted">Connection Group</span>
              <button
                type="button"
                class="text-[11px] hover:underline inline-flex items-center gap-0.5"
                style="color: var(--dbn-accent)"
                @click="showNewGroupInput = !showNewGroupInput"
              >
                <FolderPlus class="w-3 h-3" />
                {{ showNewGroupInput ? "Cancel" : "New Group" }}
              </button>
            </div>
            <div v-if="showNewGroupInput" class="flex items-center gap-1">
              <input
                v-model="newGroupName"
                class="flex-1 rounded border dbn-input px-2 py-1.5"
                placeholder="Group name..."
                @keydown.enter.prevent="handleCreateGroup"
              />
              <button
                type="button"
                :disabled="creatingGroup || !newGroupName.trim()"
                class="px-2.5 py-1.5 rounded dbn-accent-btn disabled:opacity-50"
                @click="handleCreateGroup"
              >
                Add
              </button>
            </div>
            <AppSelect
              v-else
              :model-value="form.groupId"
              :options="groupOptions"
              @update:model-value="form.groupId = String($event)"
            />
          </div>
          <label class="space-y-1">
            <span class="dbn-muted">Environment</span>
            <AppSelect
              :model-value="form.environment"
              :options="environmentOptions"
              @update:model-value="form.environment = $event as EnvironmentKind"
            />
          </label>
        </div>

        <template v-if="form.driver === 'sqlite'">
          <label class="block space-y-1">
            <span class="dbn-muted">SQLite File Path (or :memory:)</span>
            <input
              v-model="form.databasePath"
              class="w-full rounded border dbn-input px-2.5 py-1.5 font-mono"
            />
          </label>
        </template>
        <template v-else>
          <div class="grid grid-cols-3 gap-3">
            <label class="col-span-2 space-y-1">
              <span class="dbn-muted">Host</span>
              <input v-model="form.host" class="w-full rounded border dbn-input px-2.5 py-1.5" />
            </label>
            <label class="space-y-1">
              <span class="dbn-muted">Port</span>
              <input v-model="form.port" class="w-full rounded border dbn-input px-2.5 py-1.5" />
            </label>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <label class="space-y-1">
              <span class="dbn-muted">{{ form.driver === "redis" ? "DB Index" : "Database" }}</span>
              <input v-model="form.database" class="w-full rounded border dbn-input px-2.5 py-1.5" />
            </label>
            <label class="space-y-1">
              <span class="dbn-muted">Username</span>
              <input v-model="form.username" class="w-full rounded border dbn-input px-2.5 py-1.5" />
            </label>
          </div>
          <label class="block space-y-1">
            <span class="dbn-muted inline-flex items-center gap-1">
              <Lock class="w-3 h-3 text-emerald-500" />
              Password (encrypted in OS Keyring)
            </span>
            <input
              v-model="form.password"
              type="password"
              class="w-full rounded border dbn-input px-2.5 py-1.5"
              :placeholder="editing?.hasPassword ? '•••••••• (leave blank to keep existing)' : 'Enter password...'"
            />
          </label>
        </template>

        <div class="flex items-center gap-5 pt-1">
          <AppCheckbox v-model="form.readOnly" label="Read-only guard" />
          <AppCheckbox v-if="form.driver !== 'sqlite'" v-model="form.ssl" label="Use TLS/SSL" />
          <AppCheckbox v-if="form.driver !== 'sqlite'" v-model="form.sshEnabled">
            <span class="inline-flex items-center gap-1">
              <Shield class="w-3.5 h-3.5 text-blue-400" />
              SSH Tunnel
            </span>
          </AppCheckbox>
        </div>

        <!-- SSH Tunnel Configuration -->
        <div
          v-if="form.driver !== 'sqlite' && form.sshEnabled"
          class="rounded border dbn-border dbn-panel p-3 space-y-2.5"
        >
          <div class="font-medium">SSH Tunnel</div>
          <div class="grid grid-cols-3 gap-2.5">
            <label class="col-span-2 space-y-1">
              <span class="dbn-muted">SSH Host</span>
              <input v-model="form.sshHost" class="w-full rounded border dbn-input px-2 py-1" />
            </label>
            <label class="space-y-1">
              <span class="dbn-muted">SSH Port</span>
              <input v-model="form.sshPort" class="w-full rounded border dbn-input px-2 py-1" />
            </label>
          </div>
          <div class="grid grid-cols-2 gap-2.5">
            <label class="space-y-1">
              <span class="dbn-muted">SSH Username</span>
              <input v-model="form.sshUsername" class="w-full rounded border dbn-input px-2 py-1" />
            </label>
            <label class="space-y-1">
              <span class="dbn-muted">Auth Method</span>
              <AppSelect
                :model-value="form.sshAuthMethod"
                :options="sshAuthOptions"
                @update:model-value="form.sshAuthMethod = $event as 'password' | 'key'"
              />
            </label>
          </div>
          <label v-if="form.sshAuthMethod === 'password'" class="block space-y-1">
            <span class="dbn-muted">SSH Password</span>
            <input
              v-model="form.sshPassword"
              type="password"
              class="w-full rounded border dbn-input px-2 py-1"
              :placeholder="editing?.ssh?.hasPassword ? '•••••••• (keep existing)' : 'Enter SSH password...'"
            />
          </label>
          <div v-else class="grid grid-cols-2 gap-2.5">
            <label class="space-y-1">
              <span class="dbn-muted">Private Key Path</span>
              <input
                v-model="form.sshPrivateKeyPath"
                class="w-full rounded border dbn-input px-2 py-1 font-mono"
                placeholder="C:\Users\you\.ssh\id_ed25519"
              />
            </label>
            <label class="space-y-1">
              <span class="dbn-muted">Key Passphrase (optional)</span>
              <input
                v-model="form.sshPassphrase"
                type="password"
                class="w-full rounded border dbn-input px-2 py-1"
                :placeholder="editing?.ssh?.hasPassphrase ? '•••••••• (keep existing)' : ''"
              />
            </label>
          </div>
        </div>

        <div
          v-if="testResult"
          class="rounded border px-3 py-2"
          :class="
            testResult.ok
              ? 'dbn-alert-success'
              : 'dbn-alert-error'
          "
        >
          {{ testResult.message }} ({{ testResult.latencyMs }} ms)
        </div>

        <div v-if="error" class="rounded border dbn-alert-error px-3 py-2">
          {{ error }}
        </div>

        <div class="flex items-center justify-between pt-2 border-t dbn-border">
          <button
            type="button"
            :disabled="testing"
            class="px-3 py-1.5 rounded border dbn-border inline-flex items-center gap-1.5 disabled:opacity-50"
            @click="handleTestConnection"
          >
            <PlugZap class="w-3.5 h-3.5 dbn-text-warning" />
            {{ testing ? "Testing..." : "Test Connection" }}
          </button>

          <div class="flex items-center gap-2">
            <button
              type="button"
              class="px-3 py-1.5 rounded border dbn-border"
              @click="emit('update:open', false)"
            >
              Cancel
            </button>
            <button
              type="submit"
              :disabled="saving"
              class="px-3 py-1.5 rounded dbn-accent-btn font-medium disabled:opacity-50"
            >
              {{ saving ? "Saving..." : "Save Connection" }}
            </button>
          </div>
        </div>
      </form>
    </div>
  </AppModal>
</template>
