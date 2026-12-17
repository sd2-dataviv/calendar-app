"use client";

import { BellRing, Briefcase, Moon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useMeta } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { errorMessage } from "@/lib/api";
import { minutesToTime, timeToMinutes } from "@/lib/notify-prefs";
import { cn } from "@/lib/utils";
import { userService } from "@/services";
import type { NotificationChannels, PreferencesUpdate } from "@/types";

const DAYS = [
  { iso: 1, short: "M", long: "Monday" },
  { iso: 2, short: "T", long: "Tuesday" },
  { iso: 3, short: "W", long: "Wednesday" },
  { iso: 4, short: "T", long: "Thursday" },
  { iso: 5, short: "F", long: "Friday" },
  { iso: 6, short: "S", long: "Saturday" },
  { iso: 7, short: "S", long: "Sunday" },
];

function useSavePrefs() {
  const { setPrefs } = useAuth();
  const [busy, setBusy] = useState(false);
  const save = async (patch: PreferencesUpdate, message?: string) => {
    setBusy(true);
    try {
      setPrefs(await userService.updatePreferences(patch));
      if (message) toast.success(message);
      return true;
    } catch (err) {
      toast.error(errorMessage(err));
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { save, busy };
}

export function WorkingHoursCard() {
  const { prefs } = useAuth();
  const { save, busy } = useSavePrefs();
  const [days, setDays] = useState<number[]>(prefs.work_days);
  const [start, setStart] = useState(minutesToTime(prefs.work_start_minutes));
  const [end, setEnd] = useState(minutesToTime(prefs.work_end_minutes % 1440));
  const startM = timeToMinutes(start);
  const endM = end === "00:00" ? 1440 : timeToMinutes(end); // midnight = end of the day
  const invalid = startM === null || endM === null || endM <= startM;
  const dirty =
    JSON.stringify([...days].sort()) !== JSON.stringify([...prefs.work_days].sort()) ||
    startM !== prefs.work_start_minutes ||
    endM !== prefs.work_end_minutes;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Briefcase className="size-4" /> Working hours
        </CardTitle>
        <CardDescription>
          “Find a time”, the assistant and your focus-time analytics only look inside these hours.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="grid gap-2">
          <Label>Working days</Label>
          <div className="flex gap-1.5" role="group" aria-label="Working days">
            {DAYS.map((d) => {
              const on = days.includes(d.iso);
              return (
                <button
                  key={d.iso}
                  type="button"
                  aria-pressed={on}
                  aria-label={d.long}
                  title={d.long}
                  onClick={() => setDays(on ? days.filter((x) => x !== d.iso) : [...days, d.iso])}
                  className={cn(
                    "size-9 rounded-full border text-sm font-medium transition-colors",
                    on ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                  )}
                >
                  {d.short}
                </button>
              );
            })}
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div className="grid gap-2">
            <Label htmlFor="work-start">From</Label>
            <Input id="work-start" type="time" value={start} onChange={(e) => setStart(e.target.value)} className="w-36" />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="work-end">To</Label>
            <Input id="work-end" type="time" value={end} onChange={(e) => setEnd(e.target.value)} className="w-36" />
          </div>
          <Button
            disabled={!dirty || invalid || busy}
            onClick={() =>
              save(
                { work_days: [...days].sort(), work_start_minutes: startM!, work_end_minutes: endM! },
                "Working hours saved",
              )
            }
          >
            Save working hours
          </Button>
        </div>
        {invalid && <p className="text-sm text-destructive">The end time must be after the start time.</p>}
      </CardContent>
    </Card>
  );
}

const CHANNEL_ROWS: { type: string; label: string; hint: string }[] = [
  { type: "event_reminder", label: "Event reminders", hint: "Before your events start" },
  { type: "task_due", label: "Task due", hint: "When a task falls due" },
  { type: "event_invitation", label: "Invitations", hint: "When you're invited, an invitation changes, or someone replies" },
  { type: "calendar_shared", label: "Sharing", hint: "When someone shares a calendar with you" },
];

const TASK_LEADS = [
  { value: 0, label: "At the due time" },
  { value: 15, label: "15 minutes before" },
  { value: 30, label: "30 minutes before" },
  { value: 60, label: "1 hour before" },
  { value: 120, label: "2 hours before" },
  { value: 1440, label: "1 day before" },
];

function TimeField({
  id,
  label,
  minutes,
  onCommit,
  disabled,
}: {
  id: string;
  label: string;
  minutes: number;
  onCommit: (m: number) => void;
  disabled?: boolean;
}) {
  const [value, setValue] = useState(minutesToTime(minutes));
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      <Input
        id={id}
        type="time"
        className="w-32"
        value={value}
        disabled={disabled}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => {
          const m = timeToMinutes(value);
          if (m !== null && m !== minutes) onCommit(m);
        }}
      />
    </div>
  );
}

export function NotificationPreferencesCard() {
  const { prefs } = useAuth();
  const { data: meta } = useMeta();
  const { save, busy } = useSavePrefs();
  const emailOn = !!meta?.email_enabled && prefs.email_notifications;
  const channel = (type: string): NotificationChannels =>
    prefs.notification_channels[type] ?? { email: true, browser: true };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <BellRing className="size-4" /> Notification preferences
        </CardTitle>
        <CardDescription>
          Everything is kept in your notification list. Choose where else each kind of alert goes.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th className="py-2 font-medium">Alert</th>
                <th className="w-28 py-2 text-center font-medium">Browser pop-up</th>
                <th className="w-28 py-2 text-center font-medium">E-mail</th>
              </tr>
            </thead>
            <tbody>
              {CHANNEL_ROWS.map((row) => {
                const ch = channel(row.type);
                return (
                  <tr key={row.type} className="border-b last:border-0">
                    <td className="py-2.5">
                      <p className="font-medium">{row.label}</p>
                      <p className="text-xs text-muted-foreground">{row.hint}</p>
                    </td>
                    <td className="text-center">
                      <Switch
                        aria-label={`${row.label}: browser pop-up`}
                        checked={ch.browser}
                        disabled={busy}
                        onCheckedChange={(on) => save({ notification_channels: { [row.type]: { browser: on } } })}
                      />
                    </td>
                    <td className="text-center">
                      <Switch
                        aria-label={`${row.label}: e-mail`}
                        checked={emailOn && ch.email}
                        disabled={busy || !emailOn}
                        onCheckedChange={(on) => save({ notification_channels: { [row.type]: { email: on } } })}
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!emailOn && (
            <p className="mt-2 text-xs text-muted-foreground">
              Turn on e-mail notifications above to choose which alerts are e-mailed.
            </p>
          )}
        </div>

        <div className="grid gap-2">
          <Label>Task reminders</Label>
          <Select
            value={String(prefs.task_reminder_minutes)}
            onValueChange={(v) => save({ task_reminder_minutes: Number(v) }, "Task reminders updated")}
          >
            <SelectTrigger className="w-56" aria-label="Task reminder time">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {TASK_LEADS.map((o) => (
                <SelectItem key={o.value} value={String(o.value)}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">Applies to tasks you create or reschedule from now on.</p>
        </div>

        <div className="grid gap-3">
          <div className="flex items-center gap-3">
            <Switch
              id="quiet-hours"
              checked={prefs.quiet_hours_enabled}
              disabled={busy}
              onCheckedChange={(on) => save({ quiet_hours_enabled: on }, on ? "Quiet hours on" : "Quiet hours off")}
            />
            <Label htmlFor="quiet-hours" className="flex items-center gap-1.5">
              <Moon className="size-4" /> Quiet hours
            </Label>
          </div>
          <div className="flex flex-wrap gap-3 pl-12">
            <TimeField
              id="quiet-start"
              label="From"
              minutes={prefs.quiet_start_minutes}
              disabled={!prefs.quiet_hours_enabled}
              onCommit={(m) => save({ quiet_start_minutes: m }, "Quiet hours updated")}
            />
            <TimeField
              id="quiet-end"
              label="Until"
              minutes={prefs.quiet_end_minutes}
              disabled={!prefs.quiet_hours_enabled}
              onCommit={(m) => save({ quiet_end_minutes: m }, "Quiet hours updated")}
            />
          </div>
          <p className="pl-12 text-xs text-muted-foreground">
            No pop-ups during quiet hours; e-mails wait until they end. Alerts still collect in your notification list.
          </p>
        </div>

        <div className="grid gap-3">
          <Label>Summaries</Label>
          <div className="flex items-center gap-3">
            <Switch
              id="daily-agenda"
              checked={prefs.daily_agenda_enabled}
              disabled={busy}
              onCheckedChange={(on) => save({ daily_agenda_enabled: on }, on ? "Daily agenda on" : "Daily agenda off")}
            />
            <Label htmlFor="daily-agenda" className="font-normal">
              Daily agenda: today&apos;s events and tasks due
            </Label>
          </div>
          <div className="flex items-center gap-3">
            <Switch
              id="weekly-report"
              checked={prefs.weekly_report_enabled}
              disabled={busy}
              onCheckedChange={(on) => save({ weekly_report_enabled: on }, on ? "Weekly report on" : "Weekly report off")}
            />
            <Label htmlFor="weekly-report" className="font-normal">
              Weekly report on the first day of your week: time booked, meetings, focus time, tasks done
            </Label>
          </div>
          <div className="pl-12">
            <TimeField
              id="digest-time"
              label="Send at"
              minutes={prefs.digest_minutes}
              disabled={!prefs.daily_agenda_enabled && !prefs.weekly_report_enabled}
              onCommit={(m) => save({ digest_minutes: Math.min(m, 1439) }, "Summary time updated")}
            />
          </div>
          <p className="pl-12 text-xs text-muted-foreground">
            Summaries arrive in your notifications{emailOn ? " and by e-mail" : ""}.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
