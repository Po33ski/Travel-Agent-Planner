import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";

import { ApiError, parseErrorBody, toApiError } from "../api/errors.ts";
import type { ErrorBody } from "../api/types.ts";
import { useI18n } from "../i18n/i18nContext.ts";
import { CloseIcon } from "../ui/icons.tsx";
import { MAX_TOASTS, TOAST_DURATION_MS, ToastContext, type Toast, type ToastActions, type ToastKind } from "./toastContext.ts";
import "./toasts.css";

// Without the Popover API (older browsers, jsdom) a [popover] element stays hidden: the attribute is set only
// where it works, and the toasts are then a plain fixed layer (below an open dialog, but visible).
const POPOVER_SUPPORTED = typeof HTMLElement !== "undefined" && "showPopover" in HTMLElement.prototype;

function errorBodyOf(error: unknown): ErrorBody {
  if (error instanceof ApiError) return error.body;
  return parseErrorBody(error) ?? toApiError(error).body;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useI18n();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);
  const viewport = useRef<HTMLElement>(null);

  // A modal dialog sits in the browser's top layer, above everything else. The viewport is a manual popover,
  // and showing it again after each new toast puts it above an open dialog too.
  useEffect(() => {
    const element = viewport.current;
    if (!element || !POPOVER_SUPPORTED) return;
    if (element.matches(":popover-open")) element.hidePopover();
    if (toasts.length > 0) element.showPopover();
  }, [toasts]);

  const push = useCallback((kind: ToastKind, message: string, detail?: string) => {
    const id = nextId.current++;
    // Newest last; the oldest ones go when there are too many
    setToasts((current) => [...current, { id, kind, message, detail }].slice(-MAX_TOASTS));
  }, []);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  // The texts are read when a toast is shown, so the actions keep their identity when the language changes:
  // effects that depend on them (sign-in, restoring a conversation) must not run again because of a language switch
  const texts = useRef(t);
  useLayoutEffect(() => {
    texts.current = t;
  }, [t]);

  const actions = useMemo<ToastActions>(
    () => ({
      showError: (error) => {
        const body = errorBodyOf(error);
        const current = texts.current;
        // A known code in the interface language; the back end's English message for an unknown one
        const message = body.code === "UNKNOWN_ERROR" && body.message ? body.message : current.errors[body.code];
        push("error", message, body.request_id ? current.toasts.requestId(body.request_id) : undefined);
        if (import.meta.env.DEV) console.warn("[API error]", body);
      },
      showInfo: (message) => push("info", message),
      showSuccess: (message) => push("success", message),
      dismiss,
    }),
    [dismiss, push],
  );

  return (
    <ToastContext value={actions}>
      {children}
      <section
        ref={viewport}
        className="toast-viewport"
        aria-label={t.toasts.region}
        popover={POPOVER_SUPPORTED ? "manual" : undefined}
      >
        {toasts.map((toast) => (
          <ToastItem key={toast.id} toast={toast} onDismiss={dismiss} closeLabel={t.toasts.close} />
        ))}
      </section>
    </ToastContext>
  );
}

interface ToastItemProps {
  toast: Toast;
  onDismiss: (id: number) => void;
  closeLabel: string;
}

function ToastItem({ toast, onDismiss, closeLabel }: ToastItemProps) {
  useEffect(() => {
    const timer = window.setTimeout(() => onDismiss(toast.id), TOAST_DURATION_MS);
    return () => window.clearTimeout(timer);
  }, [onDismiss, toast.id]);

  return (
    <div
      className={`toast toast--${toast.kind}`}
      role={toast.kind === "error" ? "alert" : "status"}
      style={{ "--toast-duration": `${TOAST_DURATION_MS}ms` } as CSSProperties}
    >
      <div className="toast__body">
        <p className="toast__message">{toast.message}</p>
        {toast.detail ? <p className="toast__detail">{toast.detail}</p> : null}
      </div>
      <button type="button" className="icon-button toast__close" onClick={() => onDismiss(toast.id)} aria-label={closeLabel}>
        <CloseIcon />
      </button>
      <span className="toast__progress" aria-hidden="true" />
    </div>
  );
}
