"use client";

import { CalendarRange, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { DateTime } from "luxon";
import { useMemo, useState } from "react";

import { ColorDot } from "@/components/common/color-dot";
import { EmptyState } from "@/components/common/empty-state";
import { EventListItem } from "@/components/events/event-list-item";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useCategories, useEvents } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { eventDayKey } from "@/lib/datetime";
import type { CalendarEvent, CalendarType } from "@/types";

const ALL = "__all__";

export default function EventsPage() {
  const { prefs } = useAuth();
  const { openCreate } = useEventUi();
  const { data: categories = [] } = useCategories();
  const [month, setMonth] = useState(() => DateTime.now().setZone(prefs.timezone).startOf("month"));
  const [type, setType] = useState<CalendarType | null>(null);
  const [categoryId, setCategoryId] = useState<string>(ALL);
  const [filter, setFilter] = useState("");

  const query = useMemo(
    () => ({
      start: month.toUTC().toISO()!,
      end: month.plus({ months: 1 }).toUTC().toISO()!,
      ...(type ? { type } : {}),
      ...(categoryId !== ALL ? { category_id: categoryId } : {}),
    }),
    [month, type, categoryId],
  );
  const { data: events, isLoading } = useEvents(query);

  const grouped = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const map = new Map<string, CalendarEvent[]>();
    for (const e of events ?? []) {
      if (f && ![e.title, e.location, e.description].some((s) => s?.toLowerCase().includes(f))) continue;
      const k = eventDayKey(e, prefs.timezone);
      // Events that started last month still show under the first day of this month.
      const key = k < month.toISODate()! ? month.toISODate()! : k;
      map.set(key, [...(map.get(key) ?? []), e]);
    }
    return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [events, filter, prefs.timezone, month]);

  const todayKey = DateTime.now().setZone(prefs.timezone).toISODate();

  return (
    <div className="mx-auto grid max-w-4xl gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">Events</h1>
        <Button onClick={() => openCreate({ calendarType: type ?? undefined })}>
          <Plus /> New event
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon" aria-label="Previous month" onClick={() => setMonth((m) => m.minus({ months: 1 }))}>
            <ChevronLeft />
          </Button>
          <span className="w-36 text-center font-medium">{month.toFormat("LLLL yyyy")}</span>
          <Button variant="ghost" size="icon" aria-label="Next month" onClick={() => setMonth((m) => m.plus({ months: 1 }))}>
            <ChevronRight />
          </Button>
        </div>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          value={type ?? "all"}
          onValueChange={(v) => v && setType(v === "all" ? null : (v as CalendarType))}
          aria-label="Calendar type"
        >
          <ToggleGroupItem value="all">All</ToggleGroupItem>
          <ToggleGroupItem value="personal">Personal</ToggleGroupItem>
          <ToggleGroupItem value="professional">Professional</ToggleGroupItem>
        </ToggleGroup>
        <Select value={categoryId} onValueChange={setCategoryId}>
          <SelectTrigger className="w-40" size="sm" aria-label="Category">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All categories</SelectItem>
            {categories.map((c) => (
              <SelectItem key={c.id} value={c.id}>
                <ColorDot color={c.color} /> {c.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Input
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Filter this month…"
          aria-label="Filter events"
          className="h-8 w-full sm:ml-auto sm:w-56"
        />
      </div>

      <Card>
        <CardContent className="grid gap-5">
          {isLoading ? (
            <div className="grid gap-2">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : grouped.length === 0 ? (
            <EmptyState icon={CalendarRange} title="No events" description="Nothing matches this month and these filters." />
          ) : (
            grouped.map(([day, list]) => (
              <section key={day} aria-label={day}>
                <h2 className="mb-1 flex items-center gap-2 px-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                  {DateTime.fromISO(day).toFormat("cccc, d LLL")}
                  {day === todayKey && <span className="rounded bg-primary px-1.5 text-[10px] text-primary-foreground">Today</span>}
                </h2>
                <div className="grid gap-0.5">
                  {list.map((e) => (
                    <EventListItem key={e.id} event={e} />
                  ))}
                </div>
              </section>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
