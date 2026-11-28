// MSAL v5 redirect bridge (redirect.html): receives the answer of Entra External ID after a sign-in, sign-up or
// token renewal and hands it to the app (popup/iframe: BroadcastChannel; redirect: sessionStorage, then back to
// the page that started it). Bundled with the app, never from a CDN: it sees authorization codes.
import { broadcastResponseToMainFrame } from "@azure/msal-browser/redirect-bridge";

broadcastResponseToMainFrame().catch((error: unknown) => {
  console.error("Sign-in response could not be processed", error);
  window.location.replace("/");
});
