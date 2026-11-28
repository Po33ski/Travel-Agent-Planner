import { createContext, use } from "react";

import type { Api } from "../api/api.ts";
import type { ErrorBody, UserInfo } from "../api/types.ts";

export type AuthStatus = "loading" | "signedOut" | "signingIn" | "signedIn" | "notConfigured" | "unavailable";
/** msal: Entra External ID; dev: the back end's AUTH_DEV_BYPASS (header X-Dev-User) */
export type AuthMode = "msal" | "dev" | "none";

export interface AuthState {
  status: AuthStatus;
  mode: AuthMode;
  user: UserInfo | null;
  /** The first sign-in created the profile (registration on the back end) */
  isNewUser: boolean;
  error: ErrorBody | null;
}

export interface AuthActions {
  signIn: () => Promise<void>;
  signUp: () => Promise<void>;
  signInAsDevUser: (name: string) => Promise<void>;
  signOut: () => Promise<void>;
  retry: () => void;
}

export interface AuthContextValue {
  state: AuthState;
  actions: AuthActions;
  /** The API client, authenticated as the signed-in user */
  api: Api;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = use(AuthContext);
  if (!value) throw new Error("useAuth() must be used inside <AuthProvider>");
  return value;
}

export const DEV_USER_PATTERN = /^[A-Za-z0-9._-]{1,40}$/;
