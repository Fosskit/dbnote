<script setup lang="ts">
import { computed, type Component } from "vue";
import { Icon } from "@iconify/vue";
import {
  Activity,
  BookOpen,
  CalendarClock,
  Camera,
  Columns3,
  Copy,
  Database,
  Download,
  FileCode2,
  FileText,
  Filter,
  Folder,
  FolderCode,
  FolderPlus,
  KeyRound,
  Link,
  ListChecks,
  Lock,
  Package,
  Palette,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Save,
  Search,
  Server,
  Shield,
  Table2,
  Terminal,
  Trash2,
  Unlink,
} from "lucide-vue-next";
import { useTheme, type IconThemeId } from "@/composables/useTheme";

export type AppIconName =
  | "database"
  | "server"
  | "table"
  | "columns"
  | "key"
  | "notebook"
  | "diary"
  | "page"
  | "query"
  | "folder"
  | "folder-plus"
  | "sql-files"
  | "file"
  | "drivers"
  | "palette"
  | "play"
  | "save"
  | "refresh"
  | "plus"
  | "trash"
  | "search"
  | "filter"
  | "edit"
  | "lock"
  | "shield"
  | "link"
  | "unlink"
  | "activity"
  | "camera"
  | "jobs"
  | "copy"
  | "download";

const props = withDefaults(
  defineProps<{
    name: AppIconName;
    sizeClass?: string;
    forceSet?: IconThemeId;
  }>(),
  {
    sizeClass: "w-4 h-4",
  },
);

const { iconTheme } = useTheme();
const activeSet = computed(() => props.forceSet ?? iconTheme.value);

const ICON_MAP: Record<IconThemeId, Record<AppIconName, string>> = {
  lucide: {
    database: "lucide:database",
    server: "lucide:server",
    table: "lucide:table-2",
    columns: "lucide:columns-3",
    key: "lucide:key-round",
    notebook: "lucide:book-open",
    diary: "lucide:calendar-clock",
    page: "lucide:file-text",
    query: "lucide:terminal",
    folder: "lucide:folder",
    "folder-plus": "lucide:folder-plus",
    "sql-files": "lucide:folder-code",
    file: "lucide:file-code-2",
    drivers: "lucide:package",
    palette: "lucide:palette",
    play: "lucide:play",
    save: "lucide:save",
    refresh: "lucide:refresh-cw",
    plus: "lucide:plus",
    trash: "lucide:trash-2",
    search: "lucide:search",
    filter: "lucide:filter",
    edit: "lucide:pencil",
    lock: "lucide:lock",
    shield: "lucide:shield",
    link: "lucide:link",
    unlink: "lucide:unlink",
    activity: "lucide:activity",
    camera: "lucide:camera",
    jobs: "lucide:list-checks",
    copy: "lucide:copy",
    download: "lucide:download",
  },
  mdi: {
    database: "mdi:database",
    server: "mdi:server",
    table: "mdi:table",
    columns: "mdi:view-column",
    key: "mdi:key-variant",
    notebook: "mdi:notebook-outline",
    diary: "mdi:calendar-clock",
    page: "mdi:file-document-outline",
    query: "mdi:console",
    folder: "mdi:folder",
    "folder-plus": "mdi:folder-plus-outline",
    "sql-files": "mdi:folder-text",
    file: "mdi:file-code",
    drivers: "mdi:package-variant",
    palette: "mdi:palette",
    play: "mdi:play",
    save: "mdi:content-save",
    refresh: "mdi:refresh",
    plus: "mdi:plus",
    trash: "mdi:delete-outline",
    search: "mdi:magnify",
    filter: "mdi:filter-outline",
    edit: "mdi:pencil-outline",
    lock: "mdi:lock-outline",
    shield: "mdi:shield-outline",
    link: "mdi:link-variant",
    unlink: "mdi:link-variant-off",
    activity: "mdi:pulse",
    camera: "mdi:camera-outline",
    jobs: "mdi:progress-clock",
    copy: "mdi:content-copy",
    download: "mdi:download",
  },
  heroicons: {
    database: "heroicons:circle-stack",
    server: "heroicons:server",
    table: "heroicons:table-cells",
    columns: "heroicons:view-columns",
    key: "heroicons:key",
    notebook: "heroicons:book-open",
    diary: "heroicons:calendar-days",
    page: "heroicons:document",
    query: "heroicons:command-line",
    folder: "heroicons:folder",
    "folder-plus": "heroicons:folder-plus",
    "sql-files": "heroicons:folder-open",
    file: "heroicons:document-text",
    drivers: "heroicons:cube",
    palette: "heroicons:swatch",
    play: "heroicons:play",
    save: "heroicons:arrow-down-tray",
    refresh: "heroicons:arrow-path",
    plus: "heroicons:plus",
    trash: "heroicons:trash",
    search: "heroicons:magnifying-glass",
    filter: "heroicons:funnel",
    edit: "heroicons:pencil-square",
    lock: "heroicons:lock-closed",
    shield: "heroicons:shield-check",
    link: "heroicons:link",
    unlink: "heroicons:link-slash",
    activity: "heroicons:signal",
    camera: "heroicons:camera",
    jobs: "heroicons:queue-list",
    copy: "heroicons:document-duplicate",
    download: "heroicons:arrow-down-tray",
  },
  "fa6-solid": {
    database: "fa6-solid:database",
    server: "fa6-solid:server",
    table: "fa6-solid:table",
    columns: "fa6-solid:table-columns",
    key: "fa6-solid:key",
    notebook: "fa6-solid:book-open",
    diary: "fa6-solid:calendar-days",
    page: "fa6-solid:file-lines",
    query: "fa6-solid:terminal",
    folder: "fa6-solid:folder",
    "folder-plus": "fa6-solid:folder-plus",
    "sql-files": "fa6-solid:folder-open",
    file: "fa6-solid:file-code",
    drivers: "fa6-solid:box-open",
    palette: "fa6-solid:palette",
    play: "fa6-solid:play",
    save: "fa6-solid:floppy-disk",
    refresh: "fa6-solid:arrows-rotate",
    plus: "fa6-solid:plus",
    trash: "fa6-solid:trash",
    search: "fa6-solid:magnifying-glass",
    filter: "fa6-solid:filter",
    edit: "fa6-solid:pen",
    lock: "fa6-solid:lock",
    shield: "fa6-solid:shield-halved",
    link: "fa6-solid:link",
    unlink: "fa6-solid:link-slash",
    activity: "fa6-solid:wave-square",
    camera: "fa6-solid:camera",
    jobs: "fa6-solid:list-check",
    copy: "fa6-solid:copy",
    download: "fa6-solid:download",
  },
  solar: {
    database: "solar:database-bold-duotone",
    server: "solar:server-bold-duotone",
    table: "solar:widget-4-bold-duotone",
    columns: "solar:align-horizontal-spacing-bold-duotone",
    key: "solar:key-bold-duotone",
    notebook: "solar:notebook-bold-duotone",
    diary: "solar:calendar-mark-bold-duotone",
    page: "solar:document-bold-duotone",
    query: "solar:code-square-bold-duotone",
    folder: "solar:folder-bold-duotone",
    "folder-plus": "solar:folder-with-files-bold-duotone",
    "sql-files": "solar:folder-with-files-bold-duotone",
    file: "solar:document-text-bold-duotone",
    drivers: "solar:box-bold-duotone",
    palette: "solar:pallete-2-bold-duotone",
    play: "solar:play-bold-duotone",
    save: "solar:diskette-bold-duotone",
    refresh: "solar:refresh-bold-duotone",
    plus: "solar:add-circle-bold-duotone",
    trash: "solar:trash-bin-trash-bold-duotone",
    search: "solar:magnifer-bold-duotone",
    filter: "solar:filter-bold-duotone",
    edit: "solar:pen-bold-duotone",
    lock: "solar:lock-bold-duotone",
    shield: "solar:shield-bold-duotone",
    link: "solar:link-bold-duotone",
    unlink: "solar:link-broken-bold-duotone",
    activity: "solar:pulse-2-bold-duotone",
    camera: "solar:camera-bold-duotone",
    jobs: "solar:checklist-minimalistic-bold-duotone",
    copy: "solar:copy-bold",
    download: "solar:download-minimalistic-bold",
  },
};

const LUCIDE_COMPONENTS: Record<AppIconName, Component> = {
  database: Database,
  server: Server,
  table: Table2,
  columns: Columns3,
  key: KeyRound,
  notebook: BookOpen,
  diary: CalendarClock,
  page: FileText,
  query: Terminal,
  folder: Folder,
  "folder-plus": FolderPlus,
  "sql-files": FolderCode,
  file: FileCode2,
  drivers: Package,
  palette: Palette,
  play: Play,
  save: Save,
  refresh: RefreshCw,
  plus: Plus,
  trash: Trash2,
  search: Search,
  filter: Filter,
  edit: Pencil,
  lock: Lock,
  shield: Shield,
  link: Link,
  unlink: Unlink,
  activity: Activity,
  camera: Camera,
  jobs: ListChecks,
  copy: Copy,
  download: Download,
};

const resolvedIcon = computed(() => ICON_MAP[activeSet.value]?.[props.name] ?? ICON_MAP.lucide[props.name]);
</script>

<template>
  <component
    :is="LUCIDE_COMPONENTS[name]"
    v-if="activeSet === 'lucide'"
    :class="sizeClass"
    class="flex-shrink-0"
    aria-hidden="true"
  />
  <Icon v-else :icon="resolvedIcon" :class="sizeClass" class="flex-shrink-0" aria-hidden="true" />
</template>
