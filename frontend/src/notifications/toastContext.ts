import { createContext, use } from "react";

/** Every toast disappears after 5 seconds (it can be closed earlier). */
export const TOAST_DURATION_MS = 5000;
export const MAX_TOASTS = 4;

export type ToastKind = "error" | "info" | "success";

export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
  /** e.g. the request ID of an error, for the server logs */
  detail?: string;
}

export interface ToastActions {
  /** Show any thrown value or ErrorBody, translated by its error code. */
  showError: (error: unknown) => void;
  showInfo: (message: string) => void;
  showSuccess: (message: string) => void;
  dismiss: (id: number) => void;
}

export const ToastContext = createContext<ToastActions | null>(null);

export function useToasts(): ToastActions {
  const value = use(ToastContext);
  if (!value) throw new Error("useToasts() must be used inside <ToastProvider>");
  return value;
}
