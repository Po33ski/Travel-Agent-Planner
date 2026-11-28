// Sign-in with Microsoft Entra External ID through MSAL.js (v5). Loaded with import() only when the back end
// reports that sign-in is configured, so the library is not downloaded otherwise.
//
// Sign-up and sign-in happen on the tenant's hosted pages (user flow travel-planner-last-flow); the app never
// sees a password. MSAL v5 returns every answer of the identity provider through the redirect bridge page
// (redirect.html + src/redirect.ts), which must be the redirect URI registered on travel-planner-web.

import {
  InteractionRequiredAuthError,
  PromptValue,
  PublicClientApplication,
  type AccountInfo,
} from "@azure/msal-browser";

import { clientError } from "../api/errors.ts";
import type { AuthConfig } from "../api/types.ts";

export interface MsalSession {
  readonly account: AccountInfo | null;
  getAccessToken: (forceRefresh: boolean) => Promise<string>;
  signIn: () => Promise<void>;
  signUp: () => Promise<void>;
  signOut: () => Promise<void>;
}

export const REDIRECT_BRIDGE_PATH = "/redirect.html";

let sessionPromise: Promise<MsalSession> | null = null;

/** One MSAL instance per page load (React's development mode runs effects twice). */
export function getMsalSession(config: AuthConfig): Promise<MsalSession> {
  sessionPromise ??= createMsalSession(config).catch((error: unknown) => {
    sessionPromise = null;
    throw error;
  });
  return sessionPromise;
}

async function createMsalSession(config: AuthConfig): Promise<MsalSession> {
  if (!config.spa_client_id) throw clientError("SIGN_IN_FAILED", "No client ID of the web app registration.");
  const bridgeUri = new URL(REDIRECT_BRIDGE_PATH, window.location.origin).href;
  const app = new PublicClientApplication({
    auth: {
      clientId: config.spa_client_id,
      // https://<tenant>.ciamlogin.com/ — an External ID (CIAM) authority
      authority: config.authority,
      knownAuthorities: config.known_authorities,
      redirectUri: bridgeUri,
      postLogoutRedirectUri: bridgeUri,
    },
    // localStorage: the sign-in survives a new tab; MSAL encrypts the cached tokens
    cache: { cacheLocation: "localStorage" },
  });
  await app.initialize();

  // After a sign-in or sign-up the bridge comes back here with the answer cached
  const result = await app.handleRedirectPromise();
  const account = result?.account ?? app.getActiveAccount() ?? app.getAllAccounts()[0] ?? null;
  if (account) app.setActiveAccount(account);

  const scopes = config.api_scopes;

  return {
    get account() {
      return app.getActiveAccount();
    },
    async getAccessToken(forceRefresh) {
      const active = app.getActiveAccount();
      if (!active) throw clientError("SIGN_IN_FAILED", "Not signed in.");
      try {
        const token = await app.acquireTokenSilent({ scopes, account: active, forceRefresh });
        return token.accessToken;
      } catch (error) {
        if (error instanceof InteractionRequiredAuthError) {
          // The refresh token expired or consent changed: sign in again (the page navigates away)
          await app.acquireTokenRedirect({ scopes, account: active });
        }
        throw clientError("SIGN_IN_FAILED", "Could not get an access token.");
      }
    },
    signIn: () => app.loginRedirect({ scopes, prompt: PromptValue.SELECT_ACCOUNT }),
    // "create" opens the sign-up page of the user flow directly
    signUp: () => app.loginRedirect({ scopes, prompt: PromptValue.CREATE }),
    signOut: () => app.logoutRedirect({ account: app.getActiveAccount() ?? undefined }),
  };
}
