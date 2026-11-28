// Browser storage for per-viewer conveniences (language, dev user name, the open conversation). Every key has a
// version, so a later layout change can ignore old values; storage can be unavailable (private mode, blocked
// site data), so every access is guarded and the app works without it.

const PREFIX = "travel-planner.v1.";

type StorageKind = "local" | "session";

function storage(kind: StorageKind): Storage | null {
  try {
    return kind === "local" ? window.localStorage : window.sessionStorage;
  } catch {
    return null;
  }
}

export function readStored<T>(key: string, kind: StorageKind = "local"): T | null {
  try {
    const raw = storage(kind)?.getItem(PREFIX + key);
    return raw === null || raw === undefined ? null : (JSON.parse(raw) as T);
  } catch {
    return null;
  }
}

export function writeStored(key: string, value: unknown, kind: StorageKind = "local"): void {
  try {
    storage(kind)?.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // quota or blocked storage: the convenience is lost, nothing else
  }
}

export function removeStored(key: string, kind: StorageKind = "local"): void {
  try {
    storage(kind)?.removeItem(PREFIX + key);
  } catch {
    // ignored
  }
}
