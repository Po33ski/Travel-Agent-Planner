import type { AuthMode } from "./authContext.ts";
import type { MsalSession } from "./msalSession.ts";

/**
 * How the current user authenticates requests. One instance per AuthProvider; the API client asks it for the
 * headers of every request, so signing in or out never needs a new client.
 */
export class AuthSession {
  private mode: AuthMode = "none";
  private msal: MsalSession | null = null;
  private devUser: string | null = null;

  get currentMode(): AuthMode {
    return this.mode;
  }

  get msalSession(): MsalSession | null {
    return this.msal;
  }

  useDevUser(name: string | null): void {
    this.mode = "dev";
    this.msal = null;
    this.devUser = name;
  }

  useMsal(session: MsalSession): void {
    this.mode = "msal";
    this.msal = session;
    this.devUser = null;
  }

  hasDevUser(): boolean {
    return this.devUser !== null;
  }

  async headers({ forceRefresh }: { forceRefresh: boolean }): Promise<Record<string, string>> {
    if (this.mode === "dev" && this.devUser) return { "X-Dev-User": this.devUser };
    if (this.mode === "msal" && this.msal) {
      return { Authorization: `Bearer ${await this.msal.getAccessToken(forceRefresh)}` };
    }
    return {};
  }
}
