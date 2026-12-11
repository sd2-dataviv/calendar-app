import { API_URL } from "@/lib/api-url";
import { exchangePlatformToken, isNewPlatformLogin, usablePlatformToken } from "@/lib/platform-sso";
import type { TokenResponse } from "@/types";

export { API_URL };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** Field-level validation messages, keyed by field name. */
  get fieldErrors(): Record<string, string> {
    if (!Array.isArray(this.details)) return {};
    const out: Record<string, string> = {};
    for (const d of this.details as { field?: string; message?: string }[]) {
      if (d.field && d.message && !out[d.field]) out[d.field] = d.message.replace(/^Value error, /, "");
    }
    return out;
  }
}

let accessToken: string | null = null;
let onSessionExpired: (() => void) | null = null;
let refreshInFlight: Promise<TokenResponse | null> | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

export function setSessionExpiredHandler(fn: (() => void) | null) {
  onSessionExpired = fn;
}

type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export interface RequestOptions {
  method?: string;
  /** JSON-serialized, except FormData which is sent as multipart. */
  body?: unknown;
  /** "blob" returns the body as a Blob (file downloads); "response" returns the Response itself (streams). */
  responseType?: "json" | "blob" | "response";
  query?: Query;
  signal?: AbortSignal;
  /** Internal: skip the refresh-and-retry behaviour. */
  noRetry?: boolean;
}

export function buildUrl(path: string, query?: Query) {
  // A relative API_URL ("/api/v1") resolves against the page's own origin.
  const url = new URL(API_URL + path, typeof window === "undefined" ? "http://localhost" : window.location.origin);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === "") continue;
      if (Array.isArray(v)) v.forEach((item) => url.searchParams.append(k, String(item)));
      else url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

async function parseError(res: Response): Promise<ApiError> {
  try {
    const data = await res.json();
    const err = data?.error;
    if (err) return new ApiError(res.status, err.code ?? "error", err.message ?? res.statusText, err.details);
  } catch {
    /* fall through */
  }
  return new ApiError(res.status, "error", res.statusText || "Request failed");
}

async function rawRefresh(): Promise<TokenResponse | null> {
  const res = await fetch(`${API_URL}/auth/refresh`, { method: "POST", credentials: "include" });
  if (!res.ok) return null;
  return (await res.json()) as TokenResponse;
}

/** The refresh cookie, retried once: another tab may have just rotated it. */
async function cookieRefresh(): Promise<TokenResponse | null> {
  let data = await rawRefresh();
  if (!data) {
    await new Promise((r) => setTimeout(r, 400));
    data = await rawRefresh();
  }
  return data;
}

/**
 * Session operations are single-flight: concurrent callers share one request (refresh tokens
 * are rotated, so sending the same cookie twice would trip reuse detection).
 */
function exclusive(run: () => Promise<TokenResponse | null>): Promise<TokenResponse | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const data = await run();
        setAccessToken(data?.access_token ?? null);
        return data;
      } catch {
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

/**
 * Exchange the httpOnly refresh cookie for a new access token. When that fails and the app was
 * opened through WorkflowHub, sign in again with the current platform login.
 */
export function refreshSession(): Promise<TokenResponse | null> {
  return exclusive(async () => {
    const data = await cookieRefresh();
    if (data) return data;
    const token = await usablePlatformToken();
    return token ? exchangePlatformToken(token) : null;
  });
}

/**
 * First session of a page load. Follows the platform: a platform login we have not seen yet
 * (first visit, or someone else signed in to WorkflowHub) wins over the stored cookie session.
 */
export function startSession(): Promise<TokenResponse | null> {
  return exclusive(async () => {
    const token = await usablePlatformToken();
    if (token && isNewPlatformLogin(token)) {
      const data = await exchangePlatformToken(token);
      if (data) return data;
      return cookieRefresh();
    }
    const data = await cookieRefresh();
    if (data || !token) return data;
    return exchangePlatformToken(token);
  });
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const isForm = typeof FormData !== "undefined" && opts.body instanceof FormData;
  const headers: Record<string, string> = { Accept: opts.responseType === "json" || !opts.responseType ? "application/json" : "*/*" };
  if (opts.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;

  const res = await fetch(buildUrl(path, opts.query), {
    method: opts.method ?? "GET",
    headers,
    body: opts.body === undefined ? undefined : isForm ? (opts.body as FormData) : JSON.stringify(opts.body),
    credentials: "include",
    signal: opts.signal,
  });

  if (res.status === 401 && !opts.noRetry && !path.startsWith("/auth/")) {
    const refreshed = await refreshSession();
    if (refreshed) return api<T>(path, { ...opts, noRetry: true });
    onSessionExpired?.();
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  if (opts.responseType === "blob") return (await res.blob()) as T;
  if (opts.responseType === "response") return res as T;
  return (await res.json()) as T;
}

export function errorMessage(err: unknown, fallback = "Something went wrong"): string {
  if (err instanceof ApiError) {
    const fields = Object.values(err.fieldErrors);
    return fields.length ? fields[0] : err.message;
  }
  if (err instanceof Error) return err.message;
  return fallback;
}

/** Parse a newline-delimited JSON stream, yielding one object per line. */
export async function* readNdjson<T>(res: Response): AsyncGenerator<T> {
  if (!res.body) return;
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (value) buffer += value;
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) yield JSON.parse(line) as T;
    }
    if (done) break;
  }
  if (buffer.trim()) yield JSON.parse(buffer) as T;
}
