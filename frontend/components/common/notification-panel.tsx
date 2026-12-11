"use client";

import { Bell, CalendarClock, CheckCheck, ListTodo } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useMarkAllNotificationsRead, useMarkNotificationRead } from "@/hooks/queries";
import { useEventUi } from "@/hooks/use-event-ui";
import { browserNotificationsSupported, requestBrowserNotifications, useNotificationPoller } from "@/hooks/use-notifications";
import { relativeTime } from "@/lib/datetime";
import type { AppNotification } from "@/types";

export function NotificationItem({ n, onOpen }: { n: AppNotification; onOpen: (n: AppNotification) => void }) {
  const Icon = n.type === "task_due" ? ListTodo : CalendarClock;
  return (
    <button
      type="button"
      onClick={() => onOpen(n)}
      className="flex w-full items-start gap-3 rounded-lg p-2.5 text-left transition-colors hover:bg-muted"
    >
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground">
        <Icon className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className="truncate text-sm font-medium">{n.title}</span>
          {!n.read_at && <span className="size-2 shrink-0 rounded-full bg-primary" aria-label="Unread" />}
        </span>
        {n.body && <span className="line-clamp-2 block text-xs text-muted-foreground">{n.body}</span>}
        <span className="text-[11px] text-muted-foreground">{relativeTime(n.created_at)}</span>
      </span>
    </button>
  );
}

export function useOpenNotification() {
  const { openDetails } = useEventUi();
  const router = useRouter();
  const markRead = useMarkNotificationRead();
  return (
    n: Pick<AppNotification, "event_id" | "task_id"> & {
      id?: string;
      read_at?: string | null;
      occurrence_start_at?: string | null;
    },
  ) => {
    if (n.id && !n.read_at) markRead.mutate(n.id);
    if (n.event_id) openDetails(n.event_id, n.occurrence_start_at);
    else if (n.task_id) router.push("/dashboard/tasks");
  };
}

export function NotificationPanel() {
  const [open, setOpen] = useState(false);
  const openNotification = useOpenNotification();
  const { data } = useNotificationPoller(openNotification);
  const markAll = useMarkAllNotificationsRead();
  const items = data?.items ?? [];
  const count = data?.total ?? 0;
  const [permission, setPermission] = useState<string>(() =>
    browserNotificationsSupported() ? Notification.permission : "unsupported",
  );

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={`Notifications${count ? ` (${count} unread)` : ""}`}>
          <Bell />
          {count > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold text-white">
              {count > 9 ? "9+" : count}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80 p-0 sm:w-96">
        <div className="flex items-center justify-between border-b px-4 py-3">
          <h3 className="text-sm font-semibold">Notifications</h3>
          <Button variant="ghost" size="xs" disabled={!count || markAll.isPending} onClick={() => markAll.mutate()}>
            <CheckCheck /> Mark all read
          </Button>
        </div>
        {permission === "default" && (
          <div className="flex items-center justify-between gap-2 border-b bg-accent/50 px-4 py-2 text-xs">
            <span>Get desktop alerts for reminders</span>
            <Button size="xs" onClick={async () => setPermission(await requestBrowserNotifications())}>
              Enable
            </Button>
          </div>
        )}
        <ScrollArea className="max-h-96">
          <div className="p-2">
            {items.length === 0 ? (
              <p className="py-10 text-center text-sm text-muted-foreground">You&apos;re all caught up</p>
            ) : (
              items.map((n) => (
                <NotificationItem
                  key={n.id}
                  n={n}
                  onOpen={(x) => {
                    setOpen(false);
                    openNotification(x);
                  }}
                />
              ))
            )}
          </div>
        </ScrollArea>
        <div className="border-t p-2">
          <Button asChild variant="ghost" className="w-full" onClick={() => setOpen(false)}>
            <Link href="/dashboard/notifications">View all notifications</Link>
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
