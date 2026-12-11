"use client";

import { useQuery } from "@tanstack/react-query";
import { BellOff, CheckCheck } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { NotificationItem, useOpenNotification } from "@/components/common/notification-panel";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { keys, useMarkAllNotificationsRead } from "@/hooks/queries";
import { POLL_MS } from "@/hooks/use-notifications";
import { notificationService } from "@/services";

const PAGE_SIZE = 25;

export default function NotificationsPage() {
  const [tab, setTab] = useState<"all" | "unread">("all");
  const [page, setPage] = useState(0);
  const openNotification = useOpenNotification();
  const markAll = useMarkAllNotificationsRead();

  const { data, isLoading } = useQuery({
    queryKey: [...keys.notifications, "page", tab, page],
    queryFn: () =>
      notificationService.list({ unread: tab === "unread" ? true : undefined, limit: PAGE_SIZE, offset: page * PAGE_SIZE }),
    refetchInterval: POLL_MS,
  });
  const total = data?.total ?? 0;

  return (
    <div className="mx-auto grid max-w-3xl gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Notifications</h1>
        <Button variant="outline" onClick={() => markAll.mutate()} disabled={markAll.isPending}>
          <CheckCheck /> Mark all as read
        </Button>
      </div>
      <Tabs
        value={tab}
        onValueChange={(v) => {
          setTab(v as "all" | "unread");
          setPage(0);
        }}
      >
        <TabsList>
          <TabsTrigger value="all">All</TabsTrigger>
          <TabsTrigger value="unread">Unread</TabsTrigger>
        </TabsList>
      </Tabs>
      <Card>
        <CardContent>
          {isLoading ? (
            <div className="grid gap-2">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : data?.items.length ? (
            <div className="grid gap-0.5">
              {data.items.map((n) => (
                <NotificationItem key={n.id} n={n} onOpen={openNotification} />
              ))}
            </div>
          ) : (
            <EmptyState
              icon={BellOff}
              title={tab === "unread" ? "No unread notifications" : "No notifications yet"}
              description="Event reminders and task due alerts will appear here."
            />
          )}
        </CardContent>
      </Card>
      {total > PAGE_SIZE && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <Button variant="outline" size="sm" disabled={(page + 1) * PAGE_SIZE >= total} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
