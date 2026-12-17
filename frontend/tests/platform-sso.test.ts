import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getAccessToken, refreshSession, setAccessToken, startSession } from "@/lib/api";
import { PLATFORM_SESSION_URL, rememberSignOut, storeLoginToken } from "@/lib/platform-sso";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const tokenBody = (token: string) => ({ access_token: token, token_type: "bearer", expires_in: 900, user: { id: "u1" } });

const PLATFORM_TOKEN = "header.payload.signature-of-the-platform-login-aaaa";

describe("WorkflowHub platform sign-in", () => {
  const fetchMock = vi.fn();
  const urls = () => fetchMock.mock.calls.map((c) => String(c[0]));

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    localStorage.clear();
    setAccessToken(null);
    delete window.__wfhSso;
    delete window.__wfhSsoToken;
    window.history.replaceState(null, "", "/dashboard");
  });
  afterEach(() => vi.unstubAllGlobals());

  it("posts beside /api/v1, not under it", () => {
    expect(PLATFORM_SESSION_URL).toMatch(/\/api\/auth\/platform-session$/);
  });

  it("does nothing outside the platform", async () => {
    fetchMock.mockResolvedValue(json(200, tokenBody("cookie-session")));
    await expect(startSession()).resolves.toMatchObject({ access_token: "cookie-session" });
    expect(urls()).toEqual([expect.stringMatching(/\/auth\/refresh$/)]);
  });

  it("signs in with a new platform login before trying the cookie", async () => {
    window.__wfhSso = { token: async () => PLATFORM_TOKEN };
    fetchMock.mockResolvedValue(json(200, tokenBody("sso-session")));

    await expect(startSession()).resolves.toMatchObject({ access_token: "sso-session" });
    expect(urls()).toEqual([PLATFORM_SESSION_URL]);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({ token: PLATFORM_TOKEN });
    expect(getAccessToken()).toBe("sso-session");
    // The gate hands the token over on every page load, so it isn't stored.
    expect(JSON.stringify(localStorage)).not.toContain(PLATFORM_TOKEN);
  });

  it("reads #sso_token and removes it from the address bar", async () => {
    window.history.replaceState(null, "", `/dashboard#sso_token=${encodeURIComponent(PLATFORM_TOKEN)}`);
    fetchMock.mockResolvedValue(json(200, tokenBody("sso-session")));
    await startSession();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).token).toBe(PLATFORM_TOKEN);
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/dashboard");
  });

  it("takes the current platform login after a 401, but never the refused token again", async () => {
    vi.useFakeTimers();
    setAccessToken(PLATFORM_TOKEN);
    window.__wfhSso = { token: async () => PLATFORM_TOKEN };
    fetchMock.mockImplementation((url: string) =>
      Promise.resolve(url === PLATFORM_SESSION_URL ? json(200, tokenBody("again")) : json(401, { error: {} })),
    );
    const p = refreshSession();
    await vi.runAllTimersAsync();
    vi.useRealTimers();
    await expect(p).resolves.toBeNull();
    expect(urls()).not.toContain(PLATFORM_SESSION_URL);

    setAccessToken(PLATFORM_TOKEN);
    window.__wfhSso = { token: async () => PLATFORM_TOKEN.replace("aaaa", "bbbb") };
    await expect(refreshSession()).resolves.toMatchObject({ access_token: "again" });
  });

  it("keeps a login-form session across reloads until sign-out", async () => {
    storeLoginToken("form.login.token");
    fetchMock.mockImplementation(async () => json(200, tokenBody("form.login.token")));
    await expect(startSession()).resolves.toMatchObject({ access_token: "form.login.token" });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).token).toBe("form.login.token");

    await rememberSignOut();
    fetchMock.mockClear();
    await startSession();
    expect(urls()).not.toContain(PLATFORM_SESSION_URL);
  });

  it("does not sign straight back in after the user signs out", async () => {
    vi.useFakeTimers();
    window.__wfhSso = { token: async () => PLATFORM_TOKEN };
    await rememberSignOut();
    fetchMock.mockResolvedValue(json(401, { error: {} }));
    const p = startSession();
    await vi.runAllTimersAsync();
    vi.useRealTimers();
    await expect(p).resolves.toBeNull();
    expect(urls()).not.toContain(PLATFORM_SESSION_URL);

    // A different platform login (someone else signed in to WorkflowHub) does sign in.
    window.__wfhSso = { token: async () => PLATFORM_TOKEN.replace("aaaa", "bbbb") };
    fetchMock.mockResolvedValue(json(200, tokenBody("other-user")));
    await expect(startSession()).resolves.toMatchObject({ access_token: "other-user" });
  });

  it("keeps the login form when the platform refuses the token", async () => {
    vi.useFakeTimers();
    window.__wfhSso = { token: async () => PLATFORM_TOKEN };
    fetchMock.mockResolvedValue(json(401, { error: { code: "invalid_platform_token" } }));
    const p = startSession();
    await vi.runAllTimersAsync();
    vi.useRealTimers();
    await expect(p).resolves.toBeNull();
    expect(getAccessToken()).toBeNull();
  });
});
