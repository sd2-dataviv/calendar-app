"use client";

import { Loader2, Sparkles } from "lucide-react";
import { DateTime } from "luxon";
import { useMemo } from "react";

import { Button } from "@/components/ui/button";
import { useAvailability } from "@/hooks/queries";
import { formatTime } from "@/lib/datetime";
import type { TimeFormat, TimeRange } from "@/types";

const DAYS_AHEAD = 7;

/** Suggested free slots for an event of `durationMinutes`, from `fromDate` (local) on. */
export function FindTime({
  durationMinutes,
  fromDate,
  tz,
  timeFormat,
  attendees,
  onPick,
}: {
  durationMinutes: number;
  fromDate: string;
  tz: string;
  timeFormat: TimeFormat;
  attendees: string[];
  onPick: (slot: TimeRange) => void;
}) {
  const query = useMemo(() => {
    const day = DateTime.fromISO(fromDate, { zone: tz });
    const today = DateTime.now().setZone(tz).startOf("day");
    const start = (day.isValid && day > today ? day : today).startOf("day");
    return {
      start: start.toUTC().toISO()!,
      end: start.plus({ days: DAYS_AHEAD }).toUTC().toISO()!,
      duration_minutes: Math.min(Math.max(durationMinutes, 5), 720),
      with: attendees,
      limit: 12,
    };
  }, [fromDate, tz, durationMinutes, attendees]);
  const { data, isLoading, isError } = useAvailability(query);

  const byDay = useMemo(() => {
    const groups = new Map<string, TimeRange[]>();
    for (const s of data?.slots ?? []) {
      const key = DateTime.fromISO(s.start, { setZone: true }).setZone(tz).toISODate()!;
      groups.set(key, [...(groups.get(key) ?? []), s]);
    }
    return [...groups.entries()];
  }, [data, tz]);

  const included = data?.participants.filter((p) => p.included) ?? [];
  const skipped = data?.participants.filter((p) => !p.included) ?? [];

  return (
    <div className="grid gap-2 rounded-lg border bg-muted/30 p-3" aria-label="Suggested times">
      <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        <Sparkles className="size-3.5" />
        Free {durationMinutes}-minute slots in your working hours
        {included.length > 0 && ` that also suit ${included.map((p) => p.name ?? p.email).join(", ")}`}
      </p>
      {isLoading && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> Looking for free time…
        </p>
      )}
      {isError && <p className="text-sm text-destructive">Couldn&apos;t load suggestions.</p>}
      {data && byDay.length === 0 && (
        <p className="text-sm text-muted-foreground">No free slot of that length in the next {DAYS_AHEAD} days.</p>
      )}
      <div className="grid gap-1.5">
        {byDay.map(([day, slots]) => (
          <div key={day} className="flex flex-wrap items-center gap-1.5">
            <span className="w-24 text-xs text-muted-foreground">{DateTime.fromISO(day).toFormat("ccc d LLL")}</span>
            {slots.map((s) => (
              <Button key={s.start} type="button" size="xs" variant="outline" onClick={() => onPick(s)}>
                {formatTime(s.start, tz, timeFormat)}
              </Button>
            ))}
          </div>
        ))}
      </div>
      {skipped.length > 0 && (
        <ul className="text-xs text-muted-foreground">
          {skipped.map((p) => (
            <li key={p.email}>
              {p.email}: {p.reason?.toLowerCase()}, so their schedule isn&apos;t included.
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
