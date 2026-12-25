export const CONTEXT_MENU_ATTR = "data-dbn-context-menu";

export interface ContextMenuRegistration {
  activate(): void;
  setOpen(open: boolean): void;
  dispose(): void;
}

const openClosers = new Set<() => void>();
let registeredCount = 0;
let listenersAttached = false;

function isInternalScroll(event: Event): boolean {
  const target = event.target;
  return target instanceof Element && target.closest(`[${CONTEXT_MENU_ATTR}]`) !== null;
}

function closeAllMenus() {
  const closers = [...openClosers];
  openClosers.clear();
  for (const close of closers) {
    close();
  }
}

function onGlobalScroll(event: Event) {
  if (isInternalScroll(event)) return;
  closeAllMenus();
}

function onGlobalResize() {
  closeAllMenus();
}

function attachListeners() {
  if (listenersAttached || typeof window === "undefined") return;
  window.addEventListener("scroll", onGlobalScroll, true);
  window.addEventListener("resize", onGlobalResize);
  listenersAttached = true;
}

function detachListeners() {
  if (!listenersAttached || typeof window === "undefined") return;
  window.removeEventListener("scroll", onGlobalScroll, true);
  window.removeEventListener("resize", onGlobalResize);
  listenersAttached = false;
  openClosers.clear();
}

export function registerContextMenu(close: () => void): ContextMenuRegistration {
  registeredCount += 1;
  attachListeners();
  let disposed = false;

  return {
    activate() {
      if (disposed) return;
      const others = [...openClosers];
      openClosers.clear();
      for (const otherClose of others) {
        if (otherClose !== close) {
          otherClose();
        }
      }
      openClosers.add(close);
    },
    setOpen(open: boolean) {
      if (disposed) return;
      if (open) {
        openClosers.add(close);
      } else {
        openClosers.delete(close);
      }
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      openClosers.delete(close);
      registeredCount = Math.max(0, registeredCount - 1);
      if (registeredCount === 0) {
        detachListeners();
      }
    },
  };
}
