"use client";

import { AlertTriangle, Bell, CalendarCheck2, CalendarDays, ListTodo, Plus } from "lucide-react";
import { DateTime } from "luxon";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/common/empty-state";
import { EventListItem } from "@/components/events/event-list-item";
import { TaskList } from "@/components/tasks/task-list";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useDashboard, useSaveTask } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { errorMessage } from "@/lib/api";
import { eventDayKey } from "@/lib/datetime";
import type { CalendarEvent } from "@/types";

function greeting(hour: number) {
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function Stat({ icon: Icon, label, value, tone }: { icon: React.ComponentType<{ className?: string }>; label: string; value: number | string; tone: string }) {
  return (
    <Card className="py-4">
      <CardContent className="flex items-center gap-3 px-4">
        <span className={`flex size-10 items-center justify-center rounded-lg ${tone}`}>
          <Icon className="size-5" />
        </span>
        <div>
          <p className="text-2xl leading-none font-semibold">{value}</p>
          <p className="mt-1 text-xs text-muted-foreground">{label}</p>
        </div>
      </CardContent>
    </Card>
  );
}

function QuickAddTask() {
  const [title, setTitle] = useState("");
  const save = useSaveTask();
  return (
    <form
      className="flex gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!title.trim()) return;
        try {
          await save.mutateAsync({ data: { title: title.trim(), priority: "medium", status: "pending" } });
          setTitle("");
        } catch (err) {
          toast.error(errorMessage(err));
        }
      }}
    >
      <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Quick add a task…" aria-label="New task title" />
      <Button type="submit" variant="secondary" disabled={!title.trim() || save.isPending} aria-label="Add task">
        <Plus />
      </Button>
    </form>
  );
}

export default function OverviewPage() {
  const { user, prefs } = useAuth();
  const { openCreate } = useEventUi();
  const { data, isLoading } = useDashboard();
  const now = DateTime.now().setZone(prefs.timezone);

  const upcomingByDay = new Map<string, CalendarEvent[]>();
  for (const e of data?.upcoming_events ?? []) {
    const k = eventDayKey(e, prefs.timezone);
    upcomingByDay.set(k, [...(upcomingByDay.get(k) ?? []), e]);
  }
  const dueTasks = [...(data?.overdue_tasks ?? []), ...(data?.due_today_tasks ?? [])];

  return (
    <div className="mx-auto grid max-w-6xl gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm text-muted-foreground">{now.toFormat("cccc, d LLLL yyyy")}</p>
          <h1 className="text-2xl font-semibold tracking-tight">
            {greeting(now.hour)}, {user?.full_name.split(" ")[0]}
          </h1>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" asChild>
            <Link href="/dashboard/calendar">
              <CalendarDays /> Open calendar
            </Link>
          </Button>
          <Button onClick={() => openCreate()}>
            <Plus /> New event
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat icon={CalendarCheck2} label="Events today" value={data ? data.today_events.filter((e) => e.status !== "cancelled").length : "–"} tone="bg-indigo-500/10 text-indigo-600 dark:text-indigo-400" />
        <Stat icon={ListTodo} label="Open tasks" value={data?.open_task_count ?? "–"} tone="bg-emerald-500/10 text-emerald-600 dark:text-emerald-400" />
        <Stat icon={AlertTriangle} label="Overdue tasks" value={data?.overdue_tasks.length ?? "–"} tone="bg-red-500/10 text-red-600 dark:text-red-400" />
        <Stat icon={Bell} label="Unread alerts" value={data?.unread_notifications ?? "–"} tone="bg-amber-500/10 text-amber-600 dark:text-amber-400" />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="grid content-start gap-6 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle>Today&apos;s schedule</CardTitle>
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <div className="grid gap-2">
                  <Skeleton className="h-12" />
                  <Skeleton className="h-12" />
                </div>
              ) : data?.today_events.length ? (
                <div className="grid gap-0.5">
                  {data.today_events.map((e) => (
                    <EventListItem key={e.occurrence_id || e.id} event={e} />
                  ))}
                </div>
              ) : (
                <EmptyState
                  icon={CalendarDays}
                  title="Nothing scheduled today"
                  description="Enjoy the free time — or plan something."
                  action={
                    <Button size="sm" variant="outline" onClick={() => openCreate()}>
                      <Plus /> Add event
                    </Button>
                  }
                />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Upcoming · next 7 days</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              {isLoading ? (
                <Skeleton className="h-24" />
              ) : upcomingByDay.size === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">No upcoming events this week.</p>
              ) : (
                [...upcomingByDay.entries()].map(([day, events]) => (
                  <div key={day}>
                    <h3 className="mb-1 px-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                      {DateTime.fromISO(day).toFormat("cccc, d LLL")}
                    </h3>
                    <div className="grid gap-0.5">
                      {events.map((e) => (
                        <EventListItem key={e.occurrence_id || e.id} event={e} />
                      ))}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        <Card className="content-start">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Tasks due</CardTitle>
            <Button variant="link" size="sm" asChild className="h-auto p-0">
              <Link href="/dashboard/tasks">All tasks</Link>
            </Button>
          </CardHeader>
          <CardContent className="grid gap-3">
            <QuickAddTask />
            {isLoading ? (
              <Skeleton className="h-24" />
            ) : dueTasks.length ? (
              <TaskList tasks={dueTasks} compact />
            ) : (
              <EmptyState icon={ListTodo} title="No tasks due today" className="py-6" />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
