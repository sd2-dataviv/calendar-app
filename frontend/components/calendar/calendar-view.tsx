"use client";

import type { DatesSetArg, EventClickArg, EventInput } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin, { type DateClickArg } from "@fullcalendar/interaction";
import luxon3Plugin from "@fullcalendar/luxon3";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { EyeOff } from "lucide-react";
import { DateTime } from "luxon";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { CalendarToolbar } from "@/components/calendar/calendar-toolbar";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useEvents } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { addDays, allDayRange, rangeStrToUtc } from "@/lib/datetime";
import type { CalendarEvent, CalendarType, CalendarViewName } from "@/types";

/** The spec's MonthView / WeekView / DayView / YearView map onto FullCalendar view types. */
export const FC_VIEWS: Record<CalendarViewName, string> = {
  day: "timeGridDay",
  week: "timeGridWeek",
  month: "dayGridMonth",
  year: "multiMonthYear",
};

const VIEW_NAMES = Object.keys(FC_VIEWS) as CalendarViewName[];

export function toFcEvent(e: CalendarEvent): EventInput {
  const color = e.category?.color ?? e.calendar.color;
  const base = {
    id: e.id,
    title: e.title,
    backgroundColor: color,
    borderColor: color,
    textColor: "#ffffff",
    classNames: [e.status === "tentative" ? "is-tentative" : "", e.status === "cancelled" ? "is-cancelled" : ""].filter(Boolean),
    extendedProps: { location: e.location },
  };
  if (e.all_day) {
    const { startDate, endDate } = allDayRange(e);
    return { ...base, start: startDate, end: addDays(endDate, 1), allDay: true };
  }
  return { ...base, start: e.start_at, end: e.end_at, allDay: false };
}

export function CalendarView() {
  const { prefs } = useAuth();
  const { openCreate, openDetails, hiddenCalendars, showAllCalendars } = useEventUi();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const calRef = useRef<FullCalendar>(null);

  const type = (params.get("type") as CalendarType | null) ?? null;
  const dateParam = params.get("date");
  const viewParam = params.get("view") as CalendarViewName | null;
  const [view, setView] = useState<CalendarViewName>(
    viewParam && VIEW_NAMES.includes(viewParam) ? viewParam : prefs.default_view,
  );
  const [title, setTitle] = useState("");
  const [range, setRange] = useState<{ start: string; end: string } | null>(null);

  const query = useMemo(
    () => (range ? { start: range.start, end: range.end, ...(type ? { type } : {}) } : null),
    [range, type],
  );
  const { data: events, isLoading } = useEvents(query);

  const fcEvents = useMemo(
    () => (events ?? []).filter((e) => !hiddenCalendars.has(e.calendar_id)).map(toFcEvent),
    [events, hiddenCalendars],
  );
  const hiddenCount = (events?.length ?? 0) - fcEvents.length;

  // Jump when the mini calendar (or a link) changes ?date=.
  useEffect(() => {
    if (dateParam) calRef.current?.getApi().gotoDate(dateParam);
  }, [dateParam]);

  const updateParams = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };

  const api = () => calRef.current?.getApi();

  const onDatesSet = (arg: DatesSetArg) => {
    setTitle(arg.view.title);
    // Pad by a day each side so floating all-day events at the edges are always fetched.
    const start = DateTime.fromISO(rangeStrToUtc(arg.startStr, prefs.timezone)).minus({ days: 1 });
    const end = DateTime.fromISO(rangeStrToUtc(arg.endStr, prefs.timezone)).plus({ days: 1 });
    setRange({ start: start.toUTC().toISO()!, end: end.toUTC().toISO()! });
  };

  const onEventClick = (info: EventClickArg) => {
    info.jsEvent.preventDefault();
    const ev = events?.find((e) => e.id === info.event.id);
    if (ev) openDetails(ev);
  };

  const changeView = (v: CalendarViewName) => {
    setView(v);
    api()?.changeView(FC_VIEWS[v]);
    updateParams({ view: v });
  };

  const hour12 = prefs.time_format === "12h";
  const scrollTime = DateTime.now().setZone(prefs.timezone).minus({ hours: 1 }).toFormat("HH:00:00");

  return (
    <div className="flex h-full flex-col gap-4">
      <CalendarToolbar
        title={title}
        view={view}
        type={type}
        onPrev={() => api()?.prev()}
        onNext={() => api()?.next()}
        onToday={() => {
          api()?.today();
          updateParams({ date: null });
        }}
        onViewChange={changeView}
        onTypeChange={(t) => updateParams({ type: t })}
        onCreate={() => openCreate({ calendarType: type ?? undefined })}
      />
      {hiddenCount > 0 && (
        <div role="status" className="flex items-center gap-2 rounded-lg border border-dashed px-3 py-1.5 text-sm text-muted-foreground">
          <EyeOff className="size-4" />
          {hiddenCount} event{hiddenCount === 1 ? " is" : "s are"} hidden because {hiddenCount === 1 ? "its calendar is" : "their calendars are"} turned off in the sidebar.
          <Button variant="link" size="sm" className="h-auto p-0" onClick={showAllCalendars}>
            Show all
          </Button>
        </div>
      )}
      <div className="relative min-h-0 flex-1 overflow-auto rounded-xl border bg-card p-2 shadow-xs sm:p-3">
        {isLoading && !events && (
          <div className="absolute inset-3 z-10 grid gap-2 bg-card">
            <Skeleton className="h-full w-full" />
          </div>
        )}
        <FullCalendar
          ref={calRef}
          plugins={[dayGridPlugin, timeGridPlugin, multiMonthPlugin, interactionPlugin, luxon3Plugin]}
          initialView={FC_VIEWS[view]}
          initialDate={dateParam ?? undefined}
          timeZone={prefs.timezone}
          headerToolbar={false}
          firstDay={prefs.week_start}
          height={view === "year" ? "auto" : "100%"}
          events={fcEvents}
          datesSet={onDatesSet}
          eventClick={onEventClick}
          selectable
          selectMirror
          unselectAuto
          select={(info) => {
            openCreate({ start: info.startStr, end: info.endStr, allDay: info.allDay, calendarType: type ?? undefined });
            api()?.unselect();
          }}
          dateClick={(info: DateClickArg) => {
            // Year view: a click on a day drills into that day.
            if (view === "year") {
              changeView("day");
              api()?.gotoDate(info.dateStr);
            }
          }}
          navLinks
          navLinkDayClick={(date) => {
            changeView("day");
            api()?.gotoDate(date);
          }}
          nowIndicator
          dayMaxEvents={3}
          editable={false}
          scrollTime={scrollTime}
          allDayText="All day"
          eventTimeFormat={{ hour: "numeric", minute: "2-digit", hour12, meridiem: hour12 ? "short" : false }}
          slotLabelFormat={{ hour: "numeric", minute: "2-digit", hour12, meridiem: hour12 ? "short" : false }}
          multiMonthMaxColumns={3}
          fixedWeekCount={false}
        />
      </div>
    </div>
  );
}
