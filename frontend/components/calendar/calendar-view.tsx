"use client";

import type { DatesSetArg, EventApi, EventClickArg, EventDropArg, EventInput } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin, { type DateClickArg, type EventResizeDoneArg } from "@fullcalendar/interaction";
import luxon3Plugin from "@fullcalendar/luxon3";
import multiMonthPlugin from "@fullcalendar/multimonth";
import FullCalendar from "@fullcalendar/react";
import timeGridPlugin from "@fullcalendar/timegrid";
import { EyeOff, Repeat } from "lucide-react";
import { DateTime } from "luxon";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { CalendarToolbar } from "@/components/calendar/calendar-toolbar";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useEvents, useSaveEvent } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { canEdit } from "@/lib/access";
import { errorMessage } from "@/lib/api";
import { addDays, allDayRange, allDayToUtc, formatEventWhen, rangeStrToUtc } from "@/lib/datetime";
import { eventToPayload, selfIds } from "@/lib/event-actions";
import { isOccurrence } from "@/lib/recurrence";
import { eventService } from "@/services";
import type { CalendarEvent, CalendarType, CalendarViewName, EventPayload } from "@/types";

/** The spec's MonthView / WeekView / DayView / YearView map onto FullCalendar view types. */
export const FC_VIEWS: Record<CalendarViewName, string> = {
  day: "timeGridDay",
  week: "timeGridWeek",
  month: "dayGridMonth",
  year: "multiMonthYear",
};

const VIEW_NAMES = Object.keys(FC_VIEWS) as CalendarViewName[];

export function toFcEvent(e: CalendarEvent): EventInput {
  const busyOnly = e.access === "free_busy";
  const color = e.category?.color ?? e.calendar.color;
  const base = {
    id: e.occurrence_id || e.id,
    title: busyOnly ? `Busy · ${e.calendar.name}` : e.title,
    backgroundColor: color,
    borderColor: color,
    textColor: "#ffffff",
    // Only events the user may change can be dragged or resized.
    editable: canEdit(e),
    classNames: [
      // Also invitations the user hasn't said yes to.
      e.status === "tentative" || e.my_response === "needs_action" || e.my_response === "tentative" ? "is-tentative" : "",
      e.status === "cancelled" ? "is-cancelled" : "",
      busyOnly ? "is-busy" : "",
      e.access !== "owner" ? "is-shared" : "",
    ].filter(Boolean),
    extendedProps: { location: e.location, recurring: e.is_recurring && !busyOnly },
  };
  if (e.all_day) {
    const { startDate, endDate } = allDayRange(e);
    return { ...base, start: startDate, end: addDays(endDate, 1), allDay: true };
  }
  return { ...base, start: e.start_at, end: e.end_at, allDay: false };
}

/** New times for an event FullCalendar moved or resized (strings are in the calendar's zone). */
export function droppedTimes(
  fc: Pick<EventApi, "allDay" | "startStr" | "endStr">,
  original: Pick<CalendarEvent, "start_at" | "end_at" | "all_day">,
): Pick<EventPayload, "start_at" | "end_at" | "all_day"> {
  if (fc.allDay) {
    const start = fc.startStr.slice(0, 10);
    const end = fc.endStr ? fc.endStr.slice(0, 10) : addDays(start, 1);
    return { all_day: true, start_at: allDayToUtc(start), end_at: allDayToUtc(end > start ? end : addDays(start, 1)) };
  }
  const start = Date.parse(fc.startStr);
  // Dragging an all-day event into a time slot has no end: default to an hour; else keep the duration.
  const fallback = original.all_day ? 3600_000 : Date.parse(original.end_at) - Date.parse(original.start_at);
  const end = fc.endStr ? Date.parse(fc.endStr) : start + fallback;
  return { all_day: false, start_at: new Date(start).toISOString(), end_at: new Date(end).toISOString() };
}

export function CalendarView() {
  const { prefs } = useAuth();
  const { openCreate, openDetails, askScope, hiddenCalendars, showAllCalendars } = useEventUi();
  const save = useSaveEvent();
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
    const ev = events?.find((e) => (e.occurrence_id || e.id) === info.event.id);
    if (ev) openDetails(ev);
  };

  /** Drag to move / drag the edge to resize. Recurring events ask which occurrences to change. */
  const onEventChange = async (info: EventDropArg | EventResizeDoneArg) => {
    const ev = events?.find((e) => (e.occurrence_id || e.id) === info.event.id);
    if (!ev) return info.revert();
    let scope;
    if (isOccurrence(ev)) {
      scope = await askScope("move");
      if (!scope) return info.revert();
    }
    const data = { ...eventToPayload(ev), ...droppedTimes(info.event, ev) };
    try {
      await save.mutateAsync({
        target: ev,
        data,
        scope: scope ?? undefined,
        message: "endDelta" in info ? "Event resized" : "Event moved",
      });
    } catch (e) {
      info.revert();
      toast.error(errorMessage(e, "Could not move the event"));
      return;
    }
    if (!data.all_day) {
      const clashes = await eventService.conflicts(data.start_at, data.end_at, selfIds(ev)).catch(() => []);
      if (clashes.length) {
        toast.warning(`“${ev.title}” now overlaps ${clashes.length === 1 ? `“${clashes[0].title}”` : `${clashes.length} events`}`, {
          description: clashes
            .slice(0, 2)
            .map((c) => formatEventWhen(c, prefs.timezone, prefs.time_format))
            .join(" · "),
        });
      }
    }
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
          eventDrop={onEventChange}
          eventResize={onEventChange}
          eventContent={(arg) =>
            arg.event.extendedProps.recurring && !arg.event.allDay && arg.view.type.startsWith("timeGrid") ? (
              <div className="fc-event-main-frame">
                {arg.timeText && <div className="fc-event-time">{arg.timeText}</div>}
                <div className="fc-event-title-container">
                  <div className="fc-event-title fc-sticky flex items-center gap-1">
                    <Repeat className="size-3 shrink-0 opacity-80" aria-label="Repeats" />
                    {arg.event.title}
                  </div>
                </div>
              </div>
            ) : (
              true // FullCalendar's default rendering
            )
          }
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
          editable
          eventStartEditable
          eventDurationEditable
          eventResizableFromStart={false}
          snapDuration="00:15:00"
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
