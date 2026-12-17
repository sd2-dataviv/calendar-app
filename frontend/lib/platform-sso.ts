/*
 * WorkflowHub Platform SSO: sign in automatically when the platform already knows the user.
 *
 * WorkflowHub's gate stands in front of the app and adds `window.__wfhSso` to the page, which
 * hands over the user's current platform token (from `#sso_token=` on the first visit, from the
 * gate's cookie after that). That token IS the session: our backend checks it with the
 * platform's auth service, and the app then sends it as Bearer on every call. Outside the
 * platform there is no token and nothing here does anything.
 *
 * A token is only kept in storage when it came from the login form (the gate can't hand that one
 * back after a reload). A sign-out remembers just the last 24 characters, a "mark".
 */
import { API_URL } from "@/lib/api-url";
import { browserTimeZone } from "@/lib/datetime";
import type { TokenResponse } from "@/types";

declare global {
  interface Window {
    __wfhSso?: { token?: () => Promise<string | null | undefined> | string | null | undefined };
    __wfhSsoToken?: string | null;
  }
}

/** POST /api/auth/platform-session: it lives beside /api/v1, not under it. */
export const PLATFORM_SESSION_URL = `${API_URL.replace(/\/v\d+$/, "")}/auth/platform-session`;

const SIGNED_OUT_KEY = "wfh_sso_signed_out"; // the platform login the user signed out of
const TOKEN_KEY = "platform_token"; // a platform token obtained through the login form

export const tokenMark = (t: string | null | undefined) => (t ? t.slice(-24) : null);

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string | null) {
  try {
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch {
    /* storage blocked: SSO still works, it just can't remember a sign-out */
  }
}

function fragmentToken(): string | null {
  const m = (window.location.hash || "").match(/[#&]sso_token=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

/** Remove #sso_token from the address bar so a copied URL never carries a live credential. */
function stripFragmentToken() {
  const hash = window.location.hash || "";
  if (!hash.includes("sso_token=")) return;
  const rest = hash.replace(/[#&]sso_token=[^&]*/, "").replace(/^&/, "#");
  try {
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search + (rest && rest !== "#" ? rest : ""));
  } catch {
    /* the token stays visible; the exchange still works */
  }
}

/** The token of whoever is signed in to the platform right now, or null (not opened via the platform). */
export async function platformToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  const fromFragment = fragmentToken();
  let token: string | null = null;
  const host = window.__wfhSso;
  if (host && typeof host.token === "function") {
    try {
      token = (await host.token()) || null;
    } catch {
      token = null;
    }
  }
  token = token || window.__wfhSsoToken || fromFragment;
  stripFragmentToken();
  return token;
}

/** The gate's token, or null when there is none or the user signed out of that platform login. */
async function usableGateToken(): Promise<string | null> {
  const token = await platformToken();
  if (!token || tokenMark(token) === stored(SIGNED_OUT_KEY)) return null;
  return token;
}

/** Keep (or, with null, drop) a platform token obtained through the login form. */
export function storeLoginToken(token: string | null) {
  store(TOKEN_KEY, token);
}

/**
 * Sign in with the platform: whoever is signed in there right now, else the token from an earlier
 * login-form sign-in. `refused` is a token the API just answered 401 to; it isn't tried again.
 */
export async function platformSignIn(refused?: string | null): Promise<TokenResponse | null> {
  const gate = await usableGateToken();
  if (gate && gate !== refused) {
    const data = await exchangePlatformToken(gate);
    if (data) {
      storeLoginToken(null);
      return data;
    }
  }
  const saved = stored(TOKEN_KEY);
  if (!saved || saved === gate) return null;
  if (saved !== refused) {
    const data = await exchangePlatformToken(saved);
    if (data) return data;
  }
  return null;
}

/** Have the backend check a platform token and return its user. Null when refused (bad token, disabled account…). */
async function exchangePlatformToken(token: string): Promise<TokenResponse | null> {
  try {
    const res = await fetch(PLATFORM_SESSION_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ token, timezone: browserTimeZone() }),
      credentials: "include",
    });
    if (!res.ok) {
      console.warn("[SSO] platform sign-in refused:", res.status);
      return null;
    }
    return (await res.json()) as TokenResponse;
  } catch (e) {
    console.warn("[SSO] platform sign-in failed:", e instanceof Error ? e.message : e);
    return null;
  }
}

/** Sign out of THIS app: the same platform login won't sign in again; a new one will. */
export async function rememberSignOut() {
  const mark = tokenMark(await platformToken());
  if (mark) store(SIGNED_OUT_KEY, mark);
  storeLoginToken(null);
}

/** Signing in through the form lifts an earlier sign-out. */
export function forgetSignOut() {
  store(SIGNED_OUT_KEY, null);
}
