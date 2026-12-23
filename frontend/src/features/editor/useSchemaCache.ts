import { reactive } from "vue";
import { api, type ConnectionSchemaCache, type TableColumnInfo } from "@/lib/api";

const STORAGE_KEY = "dbnote.schemaCache.v1";

function loadPersisted(): Record<string, ConnectionSchemaCache> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as Record<string, ConnectionSchemaCache>) : {};
  } catch {
    return {};
  }
}

const cacheByConn = reactive<Record<string, ConnectionSchemaCache>>(loadPersisted());
const inFlight = new Map<string, Promise<ConnectionSchemaCache | null>>();
const columnInFlight = new Map<string, Promise<boolean>>();
const tableInFlight = new Map<string, Promise<boolean>>();
const recentColumnMisses = new Map<string, number>();

function persistCache() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(cacheByConn));
  } catch {
    // Ignore quota errors on very large schemas.
  }
}

function ensureEntry(connectionId: string): ConnectionSchemaCache {
  if (!cacheByConn[connectionId]) {
    cacheByConn[connectionId] = {
      connectionId,
      databases: [],
      tablesByDatabase: {},
      columnsByTable: {},
    };
  }
  return cacheByConn[connectionId];
}

function hasColumnsForDatabase(entry: ConnectionSchemaCache, database: string): boolean {
  const prefix = `${database.toLowerCase()}.`;
  return Object.keys(entry.columnsByTable).some((k) => k.toLowerCase().startsWith(prefix));
}

export function useSchemaCache() {
  function getCached(connectionId?: string | null): ConnectionSchemaCache | null {
    if (!connectionId) return null;
    return cacheByConn[connectionId] ?? null;
  }

  function seedDatabases(connectionId: string, databases: string[]) {
    const entry = ensureEntry(connectionId);
    entry.databases = databases;
    persistCache();
  }

  function seedTables(connectionId: string, database: string, tables: string[]) {
    const entry = ensureEntry(connectionId);
    if (!entry.databases.includes(database)) entry.databases.push(database);
    entry.tablesByDatabase[database] = tables;
    persistCache();
  }

  function seedColumns(connectionId: string, database: string | undefined, table: string, cols: TableColumnInfo[]) {
    const entry = ensureEntry(connectionId);
    if (database) entry.columnsByTable[`${database}.${table}`] = cols;
    entry.columnsByTable[table] = cols;
    persistCache();
  }

  async function ensureDatabaseTables(
    connectionId: string | null | undefined,
    database: string | undefined,
  ): Promise<boolean> {
    if (!connectionId || !database) return false;
    const entry = ensureEntry(connectionId);
    const existingKey = Object.keys(entry.tablesByDatabase).find(
      (k) => k.toLowerCase() === database.toLowerCase(),
    );
    if (existingKey && entry.tablesByDatabase[existingKey].length > 0) return false;

    const reqKey = `${connectionId}::db::${database.toLowerCase()}`;
    const existingReq = tableInFlight.get(reqKey);
    if (existingReq) return existingReq;

    const promise = api
      .listTables(connectionId, database)
      .then((tables) => {
        if (tables.length > 0) {
          seedTables(connectionId, database, tables);
          return true;
        }
        return false;
      })
      .catch(() => false)
      .finally(() => {
        tableInFlight.delete(reqKey);
      });

    tableInFlight.set(reqKey, promise);
    return promise;
  }

  async function ensureTableColumns(
    connectionId: string | null | undefined,
    database: string | undefined,
    table: string,
  ): Promise<boolean> {
    if (!connectionId || !table) return false;
    const entry = ensureEntry(connectionId);
    const qualified = database ? `${database}.${table}` : table;
    const lowerTarget = qualified.toLowerCase();
    const alreadyHas = Object.keys(entry.columnsByTable).some((k) => k.toLowerCase() === lowerTarget);
    if (alreadyHas) return false;

    const reqKey = `${connectionId}::${lowerTarget}`;
    const lastMiss = recentColumnMisses.get(reqKey);
    if (lastMiss && Date.now() - lastMiss < 15_000) return false;

    const existingReq = columnInFlight.get(reqKey);
    if (existingReq) return existingReq;

    const promise = api
      .listColumns(connectionId, table, database)
      .then((cols) => {
        if (cols.length > 0) {
          seedColumns(connectionId, database, table, cols);
          return true;
        }
        recentColumnMisses.set(reqKey, Date.now());
        return false;
      })
      .catch(() => {
        recentColumnMisses.set(reqKey, Date.now());
        return false;
      })
      .finally(() => {
        columnInFlight.delete(reqKey);
      });

    columnInFlight.set(reqKey, promise);
    return promise;
  }

  async function ensureSchema(
    connectionId?: string | null,
    database?: string | null,
    force = false,
  ): Promise<ConnectionSchemaCache | null> {
    if (!connectionId) return null;
    const key = `${connectionId}::${database ?? ""}`;
    const existing = cacheByConn[connectionId];
    if (
      !force &&
      existing &&
      existing.databases.length > 0 &&
      (!database ||
        ((existing.tablesByDatabase[database]?.length ?? 0) > 0 && hasColumnsForDatabase(existing, database)))
    ) {
      return existing;
    }
    if (inFlight.has(key)) return inFlight.get(key)!;

    const promise = api
      .getSchemaCache(connectionId, database || undefined, force)
      .then((res) => {
        const entry = ensureEntry(connectionId);
        entry.databases = res.databases.length ? res.databases : entry.databases;
        entry.tablesByDatabase = { ...entry.tablesByDatabase, ...res.tablesByDatabase };
        entry.columnsByTable = { ...entry.columnsByTable, ...res.columnsByTable };
        persistCache();
        return entry;
      })
      .catch(() => cacheByConn[connectionId] ?? null)
      .finally(() => {
        inFlight.delete(key);
      });

    inFlight.set(key, promise);
    return promise;
  }

  return {
    getCached,
    seedDatabases,
    seedTables,
    seedColumns,
    ensureDatabaseTables,
    ensureTableColumns,
    ensureSchema,
  };
}
