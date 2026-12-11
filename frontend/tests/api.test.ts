import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, getAccessToken, refreshSession, setAccessToken, setSessionExpiredHandler } from "@/lib/api";

const json = (status: number, body: unknown) =>
  new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const tokenBody = (token: string) => ({ access_token: token, token_type: "bearer", expires_in: 900, user: { id: "u1" } });

describe("api client", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    setAccessToken("old-token");
    setSessionExpiredHandler(null);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("sends the bearer token and parses JSON", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { ok: true }));
    await expect(api("/tasks")).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/tasks$/);
    expect(init.headers.Authorization).toBe("Bearer old-token");
    expect(init.credentials).toBe("include");
  });

  it("refreshes once on 401 and retries with the new token", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, { error: { code: "invalid_token", message: "expired" } }))
      .mockResolvedValueOnce(json(200, tokenBody("new-token")))
      .mockResolvedValueOnce(json(200, { items: [] }));

    await expect(api("/events")).resolves.toEqual({ items: [] });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1][0]).toMatch(/\/auth\/refresh$/);
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe("Bearer new-token");
    expect(getAccessToken()).toBe("new-token");
  });

  it("signals session expiry when the refresh fails", async () => {
    vi.useFakeTimers();
    const expired = vi.fn();
    setSessionExpiredHandler(expired);
    fetchMock.mockImplementation((url: string) =>
      Promise.resolve(
        url.endsWith("/auth/refresh")
          ? json(401, { error: { code: "invalid_refresh_token", message: "nope" } })
          : json(401, { error: { code: "invalid_token", message: "expired" } }),
      ),
    );
    const p = api("/events").catch((e: ApiError) => e);
    await vi.runAllTimersAsync();
    const err = (await p) as ApiError;
    vi.useRealTimers();
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
    expect(expired).toHaveBeenCalledOnce();
    expect(getAccessToken()).toBeNull();
  });

  it("shares one in-flight refresh between concurrent callers", async () => {
    fetchMock.mockResolvedValue(json(200, tokenBody("t2")));
    const [a, b] = await Promise.all([refreshSession(), refreshSession()]);
    expect(a?.access_token).toBe("t2");
    expect(b).toBe(a);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("exposes the error envelope and field errors", async () => {
    fetchMock.mockResolvedValueOnce(
      json(422, {
        error: {
          code: "validation_error",
          message: "Invalid request",
          details: [{ field: "title", message: "Value error, Must not be blank" }],
        },
      }),
    );
    const err = (await api("/tasks", { method: "POST", body: {} }).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("validation_error");
    expect(err.fieldErrors).toEqual({ title: "Must not be blank" });
  });

  it("returns undefined for 204 responses", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(api("/tasks/1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});
