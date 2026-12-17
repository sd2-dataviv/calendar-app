"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useTheme } from "next-themes";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { setAccessToken, setSessionExpiredHandler, setSessionUser, startSession } from "@/lib/api";
import { browserTimeZone } from "@/lib/datetime";
import { forgetSignOut, rememberSignOut, storeLoginToken } from "@/lib/platform-sso";
import { authService } from "@/services";
import type { Preferences, TokenResponse, User } from "@/types";

type Status = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  status: Status;
  user: User | null;
  /** The user's preferences, with safe defaults while loading. */
  prefs: Preferences;
  login: (email: string, password: string) => Promise<void>;
  register: (full_name: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (user: User) => void;
  setPrefs: (prefs: Preferences) => void;
}

export const DEFAULT_PREFS: Preferences = {
  timezone: "UTC",
  week_start: 0,
  default_view: "week",
  time_format: "12h",
  default_reminder_minutes: 10,
  theme: "system",
  email_notifications: false,
  work_start_minutes: 540,
  work_end_minutes: 1020,
  work_days: [1, 2, 3, 4, 5],
  notification_channels: {},
  task_reminder_minutes: 0,
  quiet_hours_enabled: false,
  quiet_start_minutes: 1320,
  quiet_end_minutes: 420,
  daily_agenda_enabled: false,
  weekly_report_enabled: false,
  digest_minutes: 420,
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [user, setUserState] = useState<User | null>(null);
  const queryClient = useQueryClient();
  const { setTheme } = useTheme();

  const applySession = useCallback(
    (data: TokenResponse | null) => {
      setSessionUser(data?.user.id ?? null);
      if (data) {
        setAccessToken(data.access_token);
        setUserState(data.user);
        setTheme(data.user.preferences.theme);
        setStatus("authenticated");
      } else {
        setAccessToken(null);
        setUserState(null);
        setStatus("unauthenticated");
      }
    },
    [setTheme],
  );

  useEffect(() => {
    let active = true;
    // Restores the cookie session, or signs in through WorkflowHub when opened from the platform.
    startSession().then((data) => active && applySession(data));
    setSessionExpiredHandler(() => {
      setAccessToken(null);
      setUserState(null);
      setStatus("unauthenticated");
      queryClient.clear();
    });
    return () => {
      active = false;
      setSessionExpiredHandler(null);
    };
  }, [applySession, queryClient]);

  const login = useCallback(
    async (email: string, password: string) => {
      const data = await authService.login(email, password, browserTimeZone());
      // On WorkflowHub there is no refresh cookie: keep the platform token for the next page load.
      storeLoginToken(data.platform_session ? data.access_token : null);
      forgetSignOut();
      applySession(data);
    },
    [applySession],
  );

  const register = useCallback(
    async (full_name: string, email: string, password: string) => {
      applySession(await authService.register({ full_name, email, password, timezone: browserTimeZone() }));
      forgetSignOut();
    },
    [applySession],
  );

  const logout = useCallback(async () => {
    try {
      // Opened through WorkflowHub: don't sign straight back in with the same platform login.
      await rememberSignOut();
      await authService.logout();
    } finally {
      applySession(null);
      queryClient.clear();
    }
  }, [applySession, queryClient]);

  const setPrefs = useCallback(
    (prefs: Preferences) => {
      setUserState((u) => (u ? { ...u, preferences: prefs } : u));
      setTheme(prefs.theme);
    },
    [setTheme],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      prefs: user?.preferences ?? DEFAULT_PREFS,
      login,
      register,
      logout,
      setUser: setUserState,
      setPrefs,
    }),
    [status, user, login, register, logout, setPrefs],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
