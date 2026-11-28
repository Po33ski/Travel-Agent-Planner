/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The back end's URL; empty when Vite (development) or nginx (production) serve it under the same origin. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
