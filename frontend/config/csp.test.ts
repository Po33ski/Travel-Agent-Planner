import { describe, expect, it } from "vitest";

import { apiOrigin, contentSecurityPolicy } from "./csp.ts";

describe("apiOrigin", () => {
  it("is null for an empty value (API on the same origin)", () => {
    expect(apiOrigin(undefined)).toBeNull();
    expect(apiOrigin("")).toBeNull();
    expect(apiOrigin("   ")).toBeNull();
  });

  it("keeps only the origin of the back end's URL", () => {
    expect(apiOrigin("https://travel-api.example.com/")).toBe("https://travel-api.example.com");
    expect(apiOrigin("https://travel-api.example.com:8443/base")).toBe("https://travel-api.example.com:8443");
  });

  it("allows http only for localhost", () => {
    expect(apiOrigin("http://localhost:8000")).toBe("http://localhost:8000");
    expect(() => apiOrigin("http://travel-api.example.com")).toThrow(/https/);
  });

  it("rejects a value that is not an absolute URL", () => {
    expect(() => apiOrigin("travel-api.example.com")).toThrow(/absolute URL/);
  });
});

describe("contentSecurityPolicy", () => {
  it("lets the browser connect to this origin, the back end and Entra External ID only", () => {
    const policy = contentSecurityPolicy("https://travel-api.example.com");
    expect(policy).toContain("connect-src 'self' https://travel-api.example.com https://*.ciamlogin.com;");
    expect(policy).toContain("script-src 'self';");
    expect(policy).toContain("object-src 'none'");
    expect(policy).not.toContain("login.microsoftonline.com");
  });

  it("has no back-end origin when the API is on the same origin", () => {
    expect(contentSecurityPolicy("")).toContain("connect-src 'self' https://*.ciamlogin.com;");
  });
});
