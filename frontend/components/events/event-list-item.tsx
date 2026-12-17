"use client";

import { MapPin, Repeat, Video } from "lucide-react";

import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { formatTime } from "@/lib/datetime";
import { cn } from "@/lib/utils";
import type { CalendarEvent } from "@/types";

export function EventListItem({ event, showDate = false, dateLabel }: { event: CalendarEvent; showDate?: boolean; dateLabel?: string }) {
  const { prefs } = useAuth();
  const { openDetails } = useEventUi();
  const color = event.category?.color ?? event.calendar.color;
  const time = event.all_day
    ? "All day"
    : `${formatTime(event.start_at, prefs.timezone, prefs.time_format)} – ${formatTime(event.end_at, prefs.timezone, prefs.time_format)}`;

  return (
    <button
      type="button"
      onClick={() => openDetails(event)}
      className="group flex w-full items-stretch gap-3 rounded-lg p-2 text-left transition-colors hover:bg-muted"
    >
      <span className="w-1 shrink-0 rounded-full" style={{ backgroundColor: color }} />
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-sm font-medium", event.status === "cancelled" && "line-through opacity-60")}>
          {event.is_recurring && <Repeat className="mr-1 inline size-3 align-[-1px] text-muted-foreground" aria-label="Repeats" />}
          {event.video_meeting && <Video className="mr-1 inline size-3.5 align-[-2px] text-muted-foreground" aria-label="Video meeting" />}
          {event.title}
        </span>
        <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
          {showDate && dateLabel && <span>{dateLabel} ·</span>}
          <span>{time}</span>
          {event.location && (
            <span className="flex min-w-0 items-center gap-0.5 truncate">
              <MapPin className="size-3 shrink-0" /> {event.location}
            </span>
          )}
        </span>
      </span>
      <span className="hidden self-center text-[11px] text-muted-foreground sm:block">{event.calendar.name}</span>
    </button>
  );
}
