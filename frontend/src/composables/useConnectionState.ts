import { reactive } from "vue";

export const connectedConns = reactive<Record<string, boolean>>({});

export function isConnected(connId?: string | null): boolean {
  return Boolean(connId && connectedConns[connId]);
}

export function markConnected(connId: string): void {
  connectedConns[connId] = true;
}

export function markDisconnected(connId: string): void {
  connectedConns[connId] = false;
}
