"use client";

import { CalendarDays, ListTodo, Search as SearchIcon, X } from "lucide-react";
import { DateTime } from "luxon";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { MultiSelectFilter } from "@/components/common/multi-select-filter";
import { EventListItem } from "@/components/events/event-list-item";
import { PRIORITY_STYLES, STATUS_LABELS } from "@/components/tasks/task-list";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAdvancedSearch, useCalendars, useCategories } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { formatDate, formatDateTime } from "@/lib/datetime";
import { cn } from "@/lib/utils";
import type { SearchQuery } from "@/services";
import type { EventStatus, TaskPriority, TaskStatus } from "@/types";

const PAGE = 20;
const EVENT_STATUS = [
  { value: "confirmed", label: "Confirmed" },
  { value: "tentative", label: "Tentative" },
  { value: "cancelled", label: "Cancelled" },
];
const TASK_STATUS = [
  { value: "pending", label: "Pending" },
  { value: "in_progress", label: "In progress" },
  { value: "completed", label: "Completed" },
];
const PRIORITY = [
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

type Kind = "all" | "events" | "tasks";

interface Filters {
  q: string;
  from: string;
  to: string;
  kind: Kind;
  calendars: string[];
  categories: string[];
  eventStatus: string[];
  taskStatus: string[];
  priority: string[];
  attendee: string;
}

const EMPTY: Filters = {
  q: "", from: "", to: "", kind: "all", calendars: [], categories: [], eventStatus: [], taskStatus: [], priority: [],
  attendee: "",
};

function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function toQuery(f: Filters, tz: string, offsets: { events: number; tasks: number }, kind: "events" | "tasks"): SearchQuery {
  const day = (d: string) => DateTime.fromISO(d, { zone: tz });
  // Filters for the other kind are hidden when only one kind is shown, so don't apply them.
  const ev = f.kind !== "tasks";
  const tk = f.kind !== "events";
  return {
    q: f.q.trim() || undefined,
    start: f.from ? day(f.from).toUTC().toISO()! : undefined,
    end: f.to ? day(f.to).plus({ days: 1 }).toUTC().toISO()! : undefined,
    calendar_id: f.calendars,
    category_id: ev ? f.categories : [],
    event_status: (ev ? f.eventStatus : []) as EventStatus[],
    task_status: (tk ? f.taskStatus : []) as TaskStatus[],
    priority: (tk ? f.priority : []) as TaskPriority[],
    attendee: (ev && f.attendee.trim()) || undefined,
    types: [kind],
    limit: PAGE,
    offset: offsets[kind],
  };
}

function hasCriteria(f: Filters) {
  const ev = f.kind !== "tasks";
  const tk = f.kind !== "events";
  return !!(
    f.q.trim() || f.from || f.to || f.calendars.length ||
    (ev && (f.attendee.trim() || f.categories.length || f.eventStatus.length)) ||
    (tk && (f.taskStatus.length || f.priority.length))
  );
}

function SearchPageInner() {
  const { prefs } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { data: calendars = [] } = useCalendars();
  const { data: categories = [] } = useCategories();
  const [filters, setFilters] = useState<Filters>(() => ({ ...EMPTY, q: params.get("q") ?? "" }));
  const [offsets, setOffsets] = useState({ events: 0, tasks: 0 });
  const f = useDebounced(filters);

  const set = (patch: Partial<Filters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setOffsets({ events: 0, tasks: 0 });
  };

  // Keep ?q= shareable.
  useEffect(() => {
    const q = f.q.trim();
    if ((params.get("q") ?? "") !== q) router.replace(q ? `${pathname}?q=${encodeURIComponent(q)}` : pathname, { scroll: false });
  }, [f.q, params, pathname, router]);

  const rangeError = f.from && f.to && f.to < f.from ? "The end date is before the start date" : null;
  const ready = hasCriteria(f) && !rangeError;
  const tz = prefs.timezone;
  const eventQuery = useMemo(
    () => (ready && f.kind !== "tasks" ? toQuery(f, tz, offsets, "events") : null),
    [ready, f, tz, offsets],
  );
  const taskQuery = useMemo(
    () => (ready && f.kind !== "events" ? toQuery(f, tz, offsets, "tasks") : null),
    [ready, f, tz, offsets],
  );
  const events = useAdvancedSearch(eventQuery);
  const tasks = useAdvancedSearch(taskQuery);
  const error = (events.error ?? tasks.error) as Error | null;

  const eventOnly = f.categories.length + f.eventStatus.length > 0 || !!f.attendee.trim();
  const taskOnly = f.taskStatus.length + f.priority.length > 0;
  const expanded = !!(f.from && f.to);

  return (
    <div className="mx-auto grid max-w-5xl gap-5">
      <h1 className="text-2xl font-semibold tracking-tight">Search</h1>

      <Card>
        <CardContent className="grid gap-4">
          <div className="relative">
            <SearchIcon className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              autoFocus
              aria-label="Search text"
              placeholder="Search titles, locations and notes…"
              className="h-10 pl-9 text-base"
              value={filters.q}
              onChange={(e) => set({ q: e.target.value })}
            />
          </div>

          <div className="flex flex-wrap items-end gap-3">
            <div className="grid gap-1">
              <Label htmlFor="s-from" className="text-xs text-muted-foreground">From</Label>
              <Input id="s-from" type="date" className="h-8 w-40" value={filters.from} onChange={(e) => set({ from: e.target.value })} />
            </div>
            <div className="grid gap-1">
              <Label htmlFor="s-to" className="text-xs text-muted-foreground">To</Label>
              <Input id="s-to" type="date" className="h-8 w-40" value={filters.to} min={filters.from || undefined}
                onChange={(e) => set({ to: e.target.value })} />
            </div>
            <ToggleGroup
              type="single"
              variant="outline"
              size="sm"
              value={filters.kind}
              onValueChange={(v) => v && set({ kind: v as Kind })}
              aria-label="Result type"
            >
              <ToggleGroupItem value="all">All</ToggleGroupItem>
              <ToggleGroupItem value="events">Events</ToggleGroupItem>
              <ToggleGroupItem value="tasks">Tasks</ToggleGroupItem>
            </ToggleGroup>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <MultiSelectFilter label="Calendars" options={calendars.map((c) => ({ value: c.id, label: c.name, color: c.color }))}
              selected={filters.calendars} onChange={(v) => set({ calendars: v })} />
            {filters.kind !== "tasks" && (
              <>
                <MultiSelectFilter label="Categories" options={categories.map((c) => ({ value: c.id, label: c.name, color: c.color }))}
                  selected={filters.categories} onChange={(v) => set({ categories: v })} />
                <MultiSelectFilter label="Event status" options={EVENT_STATUS} selected={filters.eventStatus}
                  onChange={(v) => set({ eventStatus: v })} />
                <Input aria-label="Attendee" placeholder="Attendee email…" className="h-8 w-48" value={filters.attendee}
                  onChange={(e) => set({ attendee: e.target.value })} />
              </>
            )}
            {filters.kind !== "events" && (
              <>
                <MultiSelectFilter label="Task status" options={TASK_STATUS} selected={filters.taskStatus}
                  onChange={(v) => set({ taskStatus: v })} />
                <MultiSelectFilter label="Priority" options={PRIORITY} selected={filters.priority}
                  onChange={(v) => set({ priority: v })} />
              </>
            )}
            {hasCriteria(filters) && (
              <Button variant="ghost" size="sm" onClick={() => set(EMPTY)}>
                <X /> Clear all
              </Button>
            )}
          </div>
          {rangeError && <p role="alert" className="text-sm text-destructive">{rangeError}</p>}
          {(eventOnly || taskOnly) && f.kind === "all" && (
            <p className="text-xs text-muted-foreground">
              {eventOnly && taskOnly
                ? "Event and task filters are both set, so nothing can match: pick one kind."
                : eventOnly
                  ? "Category, event status and attendee filters only match events."
                  : "Task status and priority filters only match tasks."}
            </p>
          )}
        </CardContent>
      </Card>

      {!hasCriteria(filters) ? (
        <EmptyState icon={SearchIcon} title="Search your calendar" description="Type a word or choose a filter to start." />
      ) : error ? (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">{error.message}</p>
      ) : (
        <div className={cn("grid gap-5", f.kind === "all" && "lg:grid-cols-2")}>
          {f.kind !== "tasks" && (
            <ResultCard
              title="Events"
              icon={CalendarDays}
              hint={expanded ? "Every occurrence in the date range" : "Repeating events are listed once"}
              loading={events.isLoading}
              total={events.data?.event_total ?? 0}
              offset={offsets.events}
              onPage={(o) => setOffsets((p) => ({ ...p, events: o }))}
            >
              {events.data?.events.map((e) => (
                <EventListItem
                  key={e.occurrence_id || e.id}
                  event={e}
                  showDate
                  dateLabel={formatDate(e.start_at, e.all_day ? "UTC" : tz, "ccc d LLL yyyy")}
                />
              ))}
            </ResultCard>
          )}
          {f.kind !== "events" && (
            <ResultCard
              title="Tasks"
              icon={ListTodo}
              loading={tasks.isLoading}
              total={tasks.data?.task_total ?? 0}
              offset={offsets.tasks}
              onPage={(o) => setOffsets((p) => ({ ...p, tasks: o }))}
            >
              {tasks.data?.tasks.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => router.push(`/dashboard/tasks?highlight=${t.id}`)}
                  className="flex w-full items-center gap-3 rounded-lg p-2 text-left hover:bg-muted"
                >
                  <span className="min-w-0 flex-1">
                    <span className={cn("block truncate text-sm font-medium", t.status === "completed" && "line-through opacity-60")}>
                      {t.title}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {STATUS_LABELS[t.status]}
                      {t.due_at && ` · due ${formatDateTime(t.due_at, tz, prefs.time_format)}`}
                    </span>
                  </span>
                  <Badge variant="outline" className={cn("capitalize", PRIORITY_STYLES[t.priority])}>{t.priority}</Badge>
                </button>
              ))}
            </ResultCard>
          )}
        </div>
      )}
    </div>
  );
}

function ResultCard({
  title,
  icon: Icon,
  hint,
  loading,
  total,
  offset,
  onPage,
  children,
}: {
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  hint?: string;
  loading: boolean;
  total: number;
  offset: number;
  onPage: (offset: number) => void;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2 text-base">
          <Icon className="size-4 text-muted-foreground" /> {title}
          <span className="text-sm font-normal text-muted-foreground" aria-label={`${total} results`}>{total}</span>
        </CardTitle>
        {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
      </CardHeader>
      <CardContent className="grid gap-0.5">
        {loading ? (
          <>
            <Skeleton className="h-11" />
            <Skeleton className="h-11" />
          </>
        ) : total === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">No matching {title.toLowerCase()}</p>
        ) : (
          children
        )}
        {total > PAGE && (
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {offset + 1}–{Math.min(offset + PAGE, total)} of {total}
            </span>
            <span className="flex gap-1">
              <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - PAGE))}>
                Previous
              </Button>
              <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => onPage(offset + PAGE)}>
                Next
              </Button>
            </span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={<Skeleton className="h-40 w-full" />}>
      <SearchPageInner />
    </Suspense>
  );
}
