/**
 * Content Security Policy of the built front end. The Vite plugin in vite.config.ts writes it into index.html and
 * redirect.html as a <meta> tag, in the production build only (the dev server needs inline scripts for React
 * Refresh).
 *
 * Why a <meta> tag and not a header in vercel.json: the back end's origin (VITE_API_BASE_URL) is known only at build
 * time, and vercel.json is static. A <meta> policy cannot carry frame-ancestors, so vercel.json sends that part as a
 * header (together with X-Frame-Options); the browser enforces both policies.
 *
 * The browser talks to this origin, to the back end (VITE_API_BASE_URL; empty = same origin, as with the Vite
 * proxy) and, for sign-in, to Entra External ID (*.ciamlogin.com: MSAL's requests and its hidden token-renewal
 * iframe; with knownAuthorities set MSAL does no instance discovery on login.microsoftonline.com). React sets a few
 * inline style attributes, hence 'unsafe-inline' for styles only. Images: own and data: (none are loaded from
 * replies, see src/chat/Markdown.tsx).
 *
 * Decision of the user (2026-11-04): if the first real sign-in needs https://login.microsoftonline.com (a request
 * to it in the browser's network list, or a CSP violation for it in the console), add it to connect-src.
 */

const SIGN_IN_ORIGIN = "https://*.ciamlogin.com";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

/**
 * The back end's origin from VITE_API_BASE_URL, or null when the API is on the same origin (empty value).
 * Throws on a value that is not an absolute https URL (http only for localhost), so a wrong setting stops the build.
 */
export function apiOrigin(apiBaseUrl: string | undefined): string | null {
  const value = apiBaseUrl?.trim();
  if (!value) return null;

  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`VITE_API_BASE_URL must be an absolute URL such as https://api.example.com, got "${value}"`);
  }
  const isLocal = LOCAL_HOSTS.has(url.hostname);
  if (url.protocol !== "https:" && !(isLocal && url.protocol === "http:")) {
    throw new Error(`VITE_API_BASE_URL must use https (http only for localhost), got "${value}"`);
  }
  return url.origin;
}

export function contentSecurityPolicy(apiBaseUrl: string | undefined): string {
  const api = apiOrigin(apiBaseUrl);
  const connectSources = ["'self'", ...(api ? [api] : []), SIGN_IN_ORIGIN];
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    `connect-src ${connectSources.join(" ")}`,
    `frame-src ${SIGN_IN_ORIGIN}`,
    "base-uri 'self'",
    `form-action 'self' ${SIGN_IN_ORIGIN}`,
    "object-src 'none'",
  ].join("; ");
}
