import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

import { contentSecurityPolicy } from "./config/csp.ts";

/**
 * Writes the Content Security Policy into every built page (index.html and redirect.html) as the first tag of
 * <head>. Build only: the dev server injects inline scripts (React Refresh) that the policy would block.
 */
function contentSecurityPolicyMeta(apiBaseUrl: string | undefined): Plugin {
  const policy = contentSecurityPolicy(apiBaseUrl);
  return {
    name: "travel-planner-csp",
    apply: "build",
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: policy }, injectTo: "head-prepend" },
    ],
  };
}

export default defineConfig(({ mode }) => {
  // BACKEND_URL and VITE_API_BASE_URL from the environment or frontend/.env.local (see .env.example)
  const env = loadEnv(mode, fileURLToPath(new URL(".", import.meta.url)), "");
  const backendUrl = env.BACKEND_URL || "http://localhost:8000";
  // The dev server forwards /api and /health to the FastAPI back end, so the browser talks to one origin:
  // no CORS in development, and the chat stream (Server-Sent Events) passes through unbuffered.
  const proxy = {
    "/api": { target: backendUrl },
    "/health": { target: backendUrl },
  };

  return {
    plugins: [react(), contentSecurityPolicyMeta(env.VITE_API_BASE_URL)],
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 4173, proxy },
    build: {
      target: "es2022",
      sourcemap: true,
      // Fonts always as files: Vite would inline one under 4 kB as a data: URL (Manrope's cyrillic-ext subset),
      // which the CSP's font-src 'self' blocks
      assetsInlineLimit: (filePath) => (/\.(woff2?|ttf|otf)$/.test(filePath) ? false : undefined),
      rolldownOptions: {
        input: {
          main: fileURLToPath(new URL("./index.html", import.meta.url)),
          // MSAL v5 redirect bridge: a separate page, served from this origin (src/auth/msalSession.ts)
          redirect: fileURLToPath(new URL("./redirect.html", import.meta.url)),
        },
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      css: false,
      restoreMocks: true,
    },
  };
});
