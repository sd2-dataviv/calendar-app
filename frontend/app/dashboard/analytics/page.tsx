"use client";

import { Download, Table2 } from "lucide-react";
import { DateTime } from "luxon";
import { useMemo, useState } from "react";

import { BarChart, BreakdownList, formatHours, Meter, StatTile } from "@/components/analytics/charts";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useAnalytics } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { errorMessage } from "@/lib/api";
import { PERIODS, periodRange, WEEKDAYS, type PeriodKey } from "@/lib/periods";
import type { Analytics } from "@/types";

function downloadCsv(a: Analytics) {
  const rows = [
    ["date", "event_hours", "meeting_hours", "events", "tasks_completed"],
    ...a.daily.map((d) => [d.date, d.event_hours, d.meeting_hours, d.events, d.tasks_completed]),
  ];
  const blob = new Blob([rows.map((r) => r.join(",")).join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `time-report-${a.daily[0]?.date ?? "period"}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function percent(v: number | null) {
  return v === null ? "—" : `${Math.round(v * 100)}%`;
}

export default function AnalyticsPage() {
  const { prefs } = useAuth();
  const [period, setPeriod] = useState<PeriodKey>("this_week");
  const [showTable, setShowTable] = useState(false);
  const range = useMemo(() => periodRange(period, prefs.timezone, prefs.week_start), [period, prefs]);
  const { data: a, isLoading, error, isFetching } = useAnalytics(range);

  const daily = useMemo(() => {
    if (!a) return [];
    return a.daily.map((d) => {
      const day = DateTime.fromISO(d.date);
      return {
        label: a.daily.length <= 7 ? day.toFormat("ccc") : day.toFormat("d"),
        title: day.toFormat("cccc d LLL"),
        values: { meetings: d.meeting_hours, other: Math.max(d.event_hours - d.meeting_hours, 0) },
      };
    });
  }, [a]);
  const labelEvery = daily.length > 45 ? 7 : daily.length > 14 ? 3 : 1;

  const fmtHour = (h: number) =>
    prefs.time_format === "24h" ? `${String(h).padStart(2, "0")}` : DateTime.fromObject({ hour: h }).toFormat("ha").toLowerCase();

  return (
    <div className="mx-auto grid max-w-6xl gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Analytics</h1>
          <p className="text-sm text-muted-foreground">
            Where your time goes, from your own calendars. Cancelled events don&apos;t count; all-day events add no hours.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Select value={period} onValueChange={(v) => setPeriod(v as PeriodKey)}>
            <SelectTrigger className="w-40" aria-label="Period">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PERIODS.map((p) => (
                <SelectItem key={p.key} value={p.key}>
                  {p.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button variant="outline" onClick={() => setShowTable((v) => !v)} aria-pressed={showTable} disabled={!a}>
            <Table2 /> {showTable ? "Hide table" : "Table"}
          </Button>
          <Button variant="outline" onClick={() => a && downloadCsv(a)} disabled={!a}>
            <Download /> CSV
          </Button>
        </div>
      </div>

      {error && <p className="text-sm text-destructive">{errorMessage(error)}</p>}
      {isLoading && !a && (
        <div className="grid gap-4 sm:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28" />
          ))}
        </div>
      )}

      {a && (
        <div className={isFetching ? "grid gap-6 opacity-70 transition-opacity" : "grid gap-6"}>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile
              label="Time booked"
              value={formatHours(a.totals.event_hours)}
              current={a.totals.event_hours}
              previous={a.previous.event_hours}
              unit=" h"
              hint={`${a.totals.events} events${a.avg_event_minutes ? ` · avg ${Math.round(a.avg_event_minutes)} min` : ""}`}
            />
            <StatTile
              label="In meetings"
              value={formatHours(a.totals.meeting_hours)}
              current={a.totals.meeting_hours}
              previous={a.previous.meeting_hours}
              unit=" h"
              hint="Events with attendees or in “Meeting”"
            />
            <StatTile
              label="Focus time"
              value={formatHours(a.totals.focus_hours)}
              current={a.totals.focus_hours}
              previous={a.previous.focus_hours}
              unit=" h"
              hint="Free blocks of 2 h+ in working hours"
            />
            <StatTile
              label="Tasks completed"
              value={String(a.totals.tasks_completed)}
              current={a.totals.tasks_completed}
              previous={a.previous.tasks_completed}
              hint={a.tasks.on_time_rate !== null ? `${percent(a.tasks.on_time_rate)} of due tasks done on time` : undefined}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Hours booked per day</CardTitle>
              <CardDescription>
                {a.busiest_day
                  ? `Busiest: ${DateTime.fromISO(a.busiest_day.date).toFormat("cccc d LLL")} with ${formatHours(a.busiest_day.event_hours)}.`
                  : "Nothing booked in this period."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <BarChart
                ariaLabel="Hours booked per day, split into meetings and other events"
                data={daily}
                labelEvery={labelEvery}
                series={[
                  { key: "meetings", label: "Meetings", color: "var(--series-1)" },
                  { key: "other", label: "Other events", color: "var(--series-2)" },
                ]}
              />
              {showTable && (
                <div className="mt-4 max-h-80 overflow-auto rounded-md border">
                  <table className="w-full text-sm tabular-nums">
                    <caption className="sr-only">Daily breakdown</caption>
                    <thead className="sticky top-0 bg-muted text-left text-xs">
                      <tr>
                        <th className="px-3 py-2 font-medium">Day</th>
                        <th className="px-3 py-2 text-right font-medium">Booked</th>
                        <th className="px-3 py-2 text-right font-medium">Meetings</th>
                        <th className="px-3 py-2 text-right font-medium">Events</th>
                        <th className="px-3 py-2 text-right font-medium">Tasks done</th>
                      </tr>
                    </thead>
                    <tbody>
                      {a.daily.map((d) => (
                        <tr key={d.date} className="border-t">
                          <td className="px-3 py-1.5">{DateTime.fromISO(d.date).toFormat("ccc d LLL")}</td>
                          <td className="px-3 py-1.5 text-right">{formatHours(d.event_hours)}</td>
                          <td className="px-3 py-1.5 text-right">{formatHours(d.meeting_hours)}</td>
                          <td className="px-3 py-1.5 text-right">{d.events}</td>
                          <td className="px-3 py-1.5 text-right">{d.tasks_completed}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Working hours booked</CardTitle>
                <CardDescription>
                  {formatHours(a.busy_working_hours)} of {formatHours(a.working_hours)} ({percent(a.utilization)}).
                  The rest is open for focus work and new meetings.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Meter value={a.busy_working_hours} max={a.working_hours} label="Share of working hours booked" />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Tasks</CardTitle>
                <CardDescription>For tasks due in this period.</CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  {[
                    ["Created", a.tasks.created],
                    ["Due", a.tasks.due],
                    ["Done on time", a.tasks.completed_on_time],
                    ["Missed", a.tasks.missed],
                  ].map(([label, v]) => (
                    <div key={label} className="rounded-lg bg-muted/50 p-3">
                      <dt className="text-xs text-muted-foreground">{label}</dt>
                      <dd className="text-xl font-semibold tabular-nums">{v}</dd>
                    </div>
                  ))}
                </dl>
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>By calendar</CardTitle>
              </CardHeader>
              <CardContent>
                <BreakdownList
                  empty="No timed events in this period."
                  items={a.by_calendar.map((b) => ({ key: b.id ?? b.name, ...b }))}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>By category</CardTitle>
              </CardHeader>
              <CardContent>
                <BreakdownList
                  empty="No timed events in this period."
                  items={a.by_category.map((b) => ({ key: b.id ?? "none", ...b }))}
                />
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Hours booked by weekday</CardTitle>
              </CardHeader>
              <CardContent>
                <BarChart
                  ariaLabel="Hours booked by weekday"
                  height={140}
                  data={a.by_weekday.map((h, i) => ({ label: WEEKDAYS[i], title: WEEKDAYS[i], values: { h } }))}
                  series={[{ key: "h", label: "Booked", color: "var(--series-1)" }]}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Hours booked by time of day</CardTitle>
              </CardHeader>
              <CardContent>
                <BarChart
                  ariaLabel="Hours booked by hour of the day"
                  height={140}
                  labelEvery={3}
                  data={a.by_hour.map((h, i) => ({
                    label: fmtHour(i),
                    title: `${fmtHour(i)}–${fmtHour((i + 1) % 24)}`,
                    values: { h },
                  }))}
                  series={[{ key: "h", label: "Booked", color: "var(--series-1)" }]}
                />
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
