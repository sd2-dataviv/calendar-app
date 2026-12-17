"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { toast } from "sonner";

import { keys } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { wantsBrowserPopup } from "@/lib/notify-prefs";
import { notificationService } from "@/services";

export const POLL_MS = 30_000;

export function browserNotificationsSupported() {
  return typeof window !== "undefined" && "Notification" in window;
}

export async function requestBrowserNotifications(): Promise<NotificationPermission | "unsupported"> {
  if (!browserNotificationsSupported()) return "unsupported";
  if (Notification.permission !== "default") return Notification.permission;
  return Notification.requestPermission();
}

/**
 * Polls unread notifications. Anything that appears after the first load triggers
 * an in-app toast and (if permitted) a native browser notification.
 */
export function useNotificationPoller(onOpen?: (n: { event_id: string | null; task_id: string | null }) => void) {
  const qc = useQueryClient();
  const { prefs } = useAuth();
  const seen = useRef<Set<string> | null>(null);
  const onOpenRef = useRef(onOpen);
  const prefsRef = useRef(prefs);
  useEffect(() => {
    onOpenRef.current = onOpen;
    prefsRef.current = prefs;
  }, [onOpen, prefs]);

  const query = useQuery({
    queryKey: [...keys.notifications, "unread"],
    queryFn: () => notificationService.list({ unread: true, limit: 20 }),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: true,
  });

  useEffect(() => {
    const items = query.data?.items;
    if (!items) return;
    if (seen.current === null) {
      seen.current = new Set(items.map((n) => n.id));
      return;
    }
    const fresh = items.filter((n) => !seen.current!.has(n.id));
    if (!fresh.length) return;
    fresh.forEach((n) => seen.current!.add(n.id));
    qc.invalidateQueries({ queryKey: keys.dashboard });
    if (fresh.some((n) => n.type === "calendar_shared")) {
      // Someone shared (or changed access to) a calendar: refresh the sidebar and events.
      qc.invalidateQueries({ queryKey: keys.calendars });
      qc.invalidateQueries({ queryKey: ["events"] });
    }
    if (fresh.some((n) => n.type === "event_invitation")) {
      // An invitation, a reply or a change to a joint event: what's on the calendar has changed.
      qc.invalidateQueries({ queryKey: ["events"] });
    }
    for (const n of fresh.slice(0, 3)) {
      const openable = !!(n.event_id || n.task_id);
      toast(n.title, {
        description: n.body?.split("\n")[0] ?? undefined,
        action: onOpenRef.current && openable ? { label: "View", onClick: () => onOpenRef.current?.(n) } : undefined,
      });
      if (
        browserNotificationsSupported() &&
        Notification.permission === "granted" &&
        wantsBrowserPopup(prefsRef.current, n.type)
      ) {
        try {
          const native = new Notification(n.title, { body: n.body ?? undefined, tag: n.id });
          native.onclick = () => {
            window.focus();
            onOpenRef.current?.(n);
          };
        } catch {
          /* some browsers only allow notifications from a service worker */
        }
      }
    }
  }, [query.data, qc]);

  return query;
}
