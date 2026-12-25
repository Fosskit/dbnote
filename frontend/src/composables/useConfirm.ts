import { reactive } from "vue";

export interface ConfirmOptions {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
}

export interface PromptOptions {
  title: string;
  message?: string;
  placeholder?: string;
  initialValue?: string;
  confirmLabel?: string;
  cancelLabel?: string;
}

export const confirmState = reactive({
  open: false,
  title: "",
  message: "",
  confirmLabel: "Confirm",
  cancelLabel: "Cancel",
  danger: false,
});

export const promptState = reactive({
  open: false,
  title: "",
  message: "",
  placeholder: "",
  value: "",
  confirmLabel: "Save",
  cancelLabel: "Cancel",
});

let pendingResolver: ((value: boolean) => void) | null = null;
let pendingPromptResolver: ((value: string | null) => void) | null = null;

export function resolveConfirm(result: boolean): void {
  confirmState.open = false;
  const resolver = pendingResolver;
  pendingResolver = null;
  if (resolver) {
    resolver(result);
  }
}

export function confirmAction(options: ConfirmOptions): Promise<boolean> {
  if (pendingResolver) {
    const prev = pendingResolver;
    pendingResolver = null;
    prev(false);
  }
  confirmState.title = options.title;
  confirmState.message = options.message;
  confirmState.confirmLabel = options.confirmLabel ?? "Confirm";
  confirmState.cancelLabel = options.cancelLabel ?? "Cancel";
  confirmState.danger = options.danger ?? false;
  confirmState.open = true;

  return new Promise<boolean>((resolve) => {
    pendingResolver = resolve;
  });
}

export function resolvePrompt(result: string | null): void {
  promptState.open = false;
  const resolver = pendingPromptResolver;
  pendingPromptResolver = null;
  if (resolver) {
    resolver(result);
  }
}

export function promptAction(options: PromptOptions): Promise<string | null> {
  if (pendingPromptResolver) {
    const prev = pendingPromptResolver;
    pendingPromptResolver = null;
    prev(null);
  }
  promptState.title = options.title;
  promptState.message = options.message ?? "";
  promptState.placeholder = options.placeholder ?? "";
  promptState.value = options.initialValue ?? "";
  promptState.confirmLabel = options.confirmLabel ?? "Save";
  promptState.cancelLabel = options.cancelLabel ?? "Cancel";
  promptState.open = true;

  return new Promise<string | null>((resolve) => {
    pendingPromptResolver = resolve;
  });
}
