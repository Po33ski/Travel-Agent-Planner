import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import { createApi } from "../api/api.ts";
import { ApiClient } from "../api/client.ts";
import { toApiError } from "../api/errors.ts";
import { useToasts } from "../notifications/toastContext.ts";
import { readStored, removeStored, writeStored } from "../utils/storage.ts";
import {
  AuthContext,
  DEV_USER_PATTERN,
  type AuthActions,
  type AuthContextValue,
  type AuthMode,
  type AuthState,
} from "./authContext.ts";
import { AuthSession } from "./authSession.ts";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
const DEV_USER_KEY = "devUser";

const INITIAL_STATE: AuthState = { status: "loading", mode: "none", user: null, isNewUser: false, error: null };

/**
 * Who the user is, for the whole app. The provider is the only place that knows how sign-in works
 * (Entra External ID through MSAL, or the back end's dev bypass); components use state and actions only.
 *
 * 1. GET /auth/config tells which mode the back end runs in.
 * 2. After a sign-in (or a sign-up on the hosted page) POST /auth/session creates or updates the profile.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const toasts = useToasts();
  const [state, setState] = useState<AuthState>(INITIAL_STATE);
  const [attempt, setAttempt] = useState(0);
  const [session] = useState(() => new AuthSession());
  const api = useMemo(() => createApi(new ApiClient(API_BASE_URL, (options) => session.headers(options))), [session]);

  // Registers the user on the first sign-in and records the visit later
  const completeSignIn = useCallback(
    async (mode: AuthMode) => {
      setState((current) => ({ ...current, status: "signingIn", mode, error: null }));
      try {
        const result = await api.startSession();
        setState({ status: "signedIn", mode, user: result.user, isNewUser: result.is_new_user, error: null });
      } catch (error) {
        const apiError = toApiError(error);
        toasts.showError(apiError);
        const unreachable = apiError.code === "NETWORK_ERROR" || apiError.status >= 500;
        setState({
          status: unreachable ? "unavailable" : "signedOut",
          mode,
          user: null,
          isNewUser: false,
          error: apiError.body,
        });
      }
    },
    [api, toasts],
  );

  useEffect(() => {
    let cancelled = false;
    async function start() {
      try {
        const config = await api.authConfig();
        if (cancelled) return;

        if (config.dev_bypass) {
          const stored = readStored<string>(DEV_USER_KEY);
          session.useDevUser(stored && DEV_USER_PATTERN.test(stored) ? stored : null);
          if (session.hasDevUser()) await completeSignIn("dev");
          else setState({ ...INITIAL_STATE, status: "signedOut", mode: "dev" });
          return;
        }

        if (!config.enabled || !config.spa_client_id || config.api_scopes.length === 0) {
          setState({ ...INITIAL_STATE, status: "notConfigured" });
          return;
        }

        // MSAL is downloaded only now (a separate chunk)
        const { getMsalSession } = await import("./msalSession.ts");
        const msal = await getMsalSession(config);
        if (cancelled) return;
        session.useMsal(msal);
        if (msal.account) await completeSignIn("msal");
        else setState({ ...INITIAL_STATE, status: "signedOut", mode: "msal" });
      } catch (error) {
        if (cancelled) return;
        setState({ ...INITIAL_STATE, status: "unavailable", error: toApiError(error).body });
      }
    }
    void start();
    return () => {
      cancelled = true;
    };
  }, [api, attempt, completeSignIn, session]);

  const actions = useMemo<AuthActions>(
    () => ({
      signIn: async () => {
        try {
          await session.msalSession?.signIn();
        } catch (error) {
          toasts.showError(toApiError(error));
        }
      },
      signUp: async () => {
        try {
          await session.msalSession?.signUp();
        } catch (error) {
          toasts.showError(toApiError(error));
        }
      },
      signInAsDevUser: async (name) => {
        if (!DEV_USER_PATTERN.test(name)) return;
        session.useDevUser(name);
        writeStored(DEV_USER_KEY, name);
        await completeSignIn("dev");
      },
      signOut: async () => {
        const msal = session.msalSession;
        if (session.currentMode === "msal" && msal) {
          await msal.signOut();
          return;
        }
        removeStored(DEV_USER_KEY);
        session.useDevUser(null);
        setState({ ...INITIAL_STATE, status: "signedOut", mode: "dev" });
      },
      retry: () => {
        setState(INITIAL_STATE);
        setAttempt((value) => value + 1);
      },
    }),
    [completeSignIn, session, toasts],
  );

  const value = useMemo<AuthContextValue>(() => ({ state, actions, api }), [state, actions, api]);
  return <AuthContext value={value}>{children}</AuthContext>;
}
