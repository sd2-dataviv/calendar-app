"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Plus, Sparkles, Video, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Controller, useFieldArray, useForm, useWatch } from "react-hook-form";

import { ColorDot } from "@/components/common/color-dot";
import { FormField } from "@/components/common/form-field";
import {
  eventFormSchema,
  eventFormToPayload,
  initialEventValues,
  type EventDefaults,
  type EventFormValues,
} from "@/components/events/event-form";
import { FindTime } from "@/components/events/find-time";
import { RepeatField } from "@/components/events/repeat-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useCalendars, useCategories, useMeta, useSaveEvent } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { writableCalendars } from "@/lib/access";
import { ApiError, errorMessage } from "@/lib/api";
import { REMINDER_OPTIONS, formatEventWhen, localToUtcIso, utcToLocalParts } from "@/lib/datetime";
import { selfIds } from "@/lib/event-actions";
import { isOccurrence, reanchorRule } from "@/lib/recurrence";
import { cn } from "@/lib/utils";
import { eventService } from "@/services";
import type { CalendarEvent, TimeFormat } from "@/types";

function useDebounced<T>(value: T, ms: number) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Advisory overlap warning for timed events; saving is never blocked. */
function ConflictWarning({
  range,
  exclude,
  tz,
  timeFormat,
}: {
  range: { start: string; end: string } | null;
  exclude: string[];
  tz: string;
  timeFormat: TimeFormat;
}) {
  const debounced = useDebounced(range, 400);
  const { data } = useQuery({
    queryKey: ["events", "conflicts", debounced, exclude],
    queryFn: ({ signal }) => eventService.conflicts(debounced!.start, debounced!.end, exclude, signal),
    enabled: !!debounced,
    staleTime: 15_000,
    retry: false,
  });
  if (!range || !data?.length) return null;
  return (
    <div role="status" className="flex gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" />
      <div className="min-w-0">
        <p className="font-medium">Overlaps with {data.length === 1 ? "another event" : `${data.length} events`}</p>
        <ul className="text-xs text-muted-foreground">
          {data.slice(0, 3).map((e) => (
            <li key={e.occurrence_id} className="truncate">
              {e.title} · {formatEventWhen(e, tz, timeFormat)}
            </li>
          ))}
          {data.length > 3 && <li>and {data.length - 3} more</li>}
        </ul>
      </div>
    </div>
  );
}

const NONE = "__none__";

export function EventModal({
  open,
  onOpenChange,
  event,
  defaults,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  event?: CalendarEvent | null;
  defaults?: EventDefaults;
}) {
  const { data: allCalendars = [] } = useCalendars();
  const calendars = writableCalendars(allCalendars);
  const { prefs } = useAuth();
  const tz = prefs.timezone;
  const occurrence = !!event && isOccurrence(event);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{event ? "Edit event" : "New event"}</DialogTitle>
          <DialogDescription>
            Times are shown in {tz.replace(/_/g, " ")}.
            {occurrence && " This is one event in a series: you'll choose which events to change when you save."}
          </DialogDescription>
        </DialogHeader>
        {open && calendars.length > 0 && (
          <EventForm
            key={event?.occurrence_id ?? "new"}
            initial={initialEventValues({
              event,
              defaults,
              tz,
              calendars,
              defaultReminder: prefs.default_reminder_minutes,
            })}
            target={event ?? null}
            tz={tz}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function EventForm({
  initial,
  target,
  tz,
  onDone,
}: {
  initial: EventFormValues;
  target: CalendarEvent | null;
  tz: string;
  onDone: () => void;
}) {
  const { prefs } = useAuth();
  const { askScope } = useEventUi();
  const { data: allCalendars = [] } = useCalendars();
  const calendars = writableCalendars(allCalendars);
  const { data: categories = [] } = useCategories();
  const save = useSaveEvent();
  const { data: meta } = useMeta();
  const [formError, setFormError] = useState<string | null>(null);
  const [attendeeInput, setAttendeeInput] = useState("");
  const [findOpen, setFindOpen] = useState(false);

  const form = useForm<EventFormValues>({ resolver: zodResolver(eventFormSchema), defaultValues: initial });
  const { register, control, handleSubmit, setValue, formState } = form;
  const errors = formState.errors;
  const attendees = useFieldArray({ control, name: "attendees" });
  const allDay = useWatch({ control, name: "allDay" });
  const startDate = useWatch({ control, name: "startDate" });
  const reminders = useWatch({ control, name: "reminders" });
  const [startTime, endDate, endTime] = useWatch({ control, name: ["startTime", "endDate", "endTime"] });
  const calendarId = useWatch({ control, name: "calendarId" });
  const attendeeValues = useWatch({ control, name: "attendees" });
  const prevStartDate = useRef(startDate);
  // Categories and reminders are personal: on someone else's calendar they stay the owner's.
  const ownCalendar = allCalendars.find((c) => c.id === calendarId)?.access_role === "owner";
  const prevCalendar = useRef(calendarId);
  useEffect(() => {
    if (prevCalendar.current !== calendarId && !ownCalendar) setValue("categoryId", "");
    prevCalendar.current = calendarId;
  }, [calendarId, ownCalendar, setValue]);

  // Keep the end date from falling before the start date, and keep "weekly on <day>"-style
  // repeat presets anchored to the (new) start date.
  useEffect(() => {
    if (form.getValues("endDate") < startDate) setValue("endDate", startDate);
    if (prevStartDate.current !== startDate && /^\d{4}-\d{2}-\d{2}$/.test(startDate)) {
      const rule = form.getValues("rrule");
      const next = reanchorRule(rule || null, prevStartDate.current, startDate) ?? "";
      if (next !== rule) setValue("rrule", next);
      prevStartDate.current = startDate;
    }
  }, [startDate, form, setValue]);

  let conflictRange: { start: string; end: string } | null = null;
  if (!allDay && /^\d{2}:\d{2}$/.test(startTime) && /^\d{2}:\d{2}$/.test(endTime)) {
    try {
      const s = localToUtcIso(startDate, startTime, tz);
      const e = localToUtcIso(endDate, endTime, tz);
      if (e > s) conflictRange = { start: s, end: e };
    } catch {
      /* incomplete date */
    }
  }

  const durationMinutes = conflictRange
    ? Math.round((Date.parse(conflictRange.end) - Date.parse(conflictRange.start)) / 60000) || 30
    : 30;
  const attendeeEmails = useMemo(
    () => (attendeeValues ?? []).map((a) => a.email).filter(Boolean),
    [attendeeValues],
  );
  const pickSlot = (slot: { start: string; end: string }) => {
    const s = utcToLocalParts(slot.start, tz);
    const e = utcToLocalParts(slot.end, tz);
    setValue("startDate", s.date, { shouldValidate: true });
    setValue("startTime", s.time, { shouldValidate: true });
    setValue("endDate", e.date, { shouldValidate: true });
    setValue("endTime", e.time, { shouldValidate: true });
    setFindOpen(false);
  };

  const toggleReminder = (m: number) =>
    setValue("reminders", reminders.includes(m) ? reminders.filter((x) => x !== m) : [...reminders, m], {
      shouldValidate: true,
    });

  const addAttendee = () => {
    const email = attendeeInput.trim();
    if (!email) return;
    if (attendees.fields.some((a) => a.email.toLowerCase() === email.toLowerCase())) {
      setAttendeeInput("");
      return;
    }
    attendees.append({ email, name: "" });
    setAttendeeInput("");
  };

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    let scope;
    if (target && isOccurrence(target)) {
      scope = await askScope("edit");
      if (!scope) return;
    }
    try {
      await save.mutateAsync({ target, data: eventFormToPayload(values, tz), scope: scope ?? undefined });
      onDone();
    } catch (e) {
      setFormError(e instanceof ApiError && e.status === 422 ? errorMessage(e) : errorMessage(e, "Could not save event"));
    }
  });

  return (
    <form
      onSubmit={(e) => {
        addAttendee(); // an address that was typed but not added yet would otherwise be lost
        return onSubmit(e);
      }}
      className="grid gap-4"
      noValidate
    >
      <FormField label="Title" htmlFor="ev-title" error={errors.title?.message}>
        <Input id="ev-title" placeholder="Add a title" autoFocus className="text-base" {...register("title")} />
      </FormField>

      <div className="flex items-center gap-2">
        <Controller
          control={control}
          name="allDay"
          render={({ field }) => <Switch id="ev-allday" checked={field.value} onCheckedChange={field.onChange} />}
        />
        <Label htmlFor="ev-allday">All day</Label>
      </div>

      <div className="grid gap-3">
        <FormField label="Starts" htmlFor="ev-start-date" error={errors.startDate?.message ?? errors.startTime?.message}>
          <div className="flex gap-2">
            <Input id="ev-start-date" type="date" className="flex-1" {...register("startDate")} />
            {!allDay && <Input aria-label="Start time" type="time" className="w-36" {...register("startTime")} />}
          </div>
        </FormField>
        <FormField label="Ends" htmlFor="ev-end-date" error={errors.endDate?.message ?? errors.endTime?.message}>
          <div className="flex gap-2">
            <Input id="ev-end-date" type="date" className="flex-1" {...register("endDate")} />
            {!allDay && <Input aria-label="End time" type="time" className="w-36" {...register("endTime")} />}
          </div>
        </FormField>
      </div>

      {!allDay && (
        <div className="-mt-2 flex justify-end">
          <Button type="button" variant="ghost" size="sm" aria-expanded={findOpen} onClick={() => setFindOpen((o) => !o)}>
            <Sparkles /> {findOpen ? "Hide suggestions" : "Find a time"}
          </Button>
        </div>
      )}
      {!allDay && findOpen && (
        <FindTime
          durationMinutes={durationMinutes}
          fromDate={startDate}
          tz={tz}
          timeFormat={prefs.time_format}
          attendees={attendeeEmails}
          onPick={pickSlot}
        />
      )}

      <FormField label="Repeat" error={errors.rrule?.message}>
        <Controller
          control={control}
          name="rrule"
          render={({ field }) => (
            <RepeatField value={field.value} onChange={field.onChange} startDate={startDate} tz={allDay ? "UTC" : tz} />
          )}
        />
      </FormField>

      <ConflictWarning range={conflictRange} exclude={selfIds(target)} tz={tz} timeFormat={prefs.time_format} />

      <div className="grid gap-3 sm:grid-cols-3">
        <FormField label="Calendar" error={errors.calendarId?.message}>
          <Controller
            control={control}
            name="calendarId"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange}>
                <SelectTrigger className="w-full" aria-label="Calendar">
                  <SelectValue placeholder="Calendar" />
                </SelectTrigger>
                <SelectContent>
                  {calendars.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      <ColorDot color={c.color} /> {c.name}
                      {c.owner && <span className="text-xs text-muted-foreground">· {c.owner.full_name}</span>}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
        <FormField label="Category">
          <Controller
            control={control}
            name="categoryId"
            render={({ field }) => (
              <Select
                value={field.value || NONE}
                onValueChange={(v) => field.onChange(v === NONE ? "" : v)}
                disabled={!ownCalendar}
              >
                <SelectTrigger
                  className="w-full"
                  aria-label="Category"
                  title={ownCalendar ? undefined : "Categories are personal; not available on calendars shared with you"}
                >
                  <SelectValue placeholder="None" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>None</SelectItem>
                  {categories.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      <ColorDot color={c.color} /> {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
        <FormField label="Status">
          <Controller
            control={control}
            name="status"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange}>
                <SelectTrigger className="w-full" aria-label="Status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="confirmed">Confirmed</SelectItem>
                  <SelectItem value="tentative">Tentative</SelectItem>
                  <SelectItem value="cancelled">Cancelled</SelectItem>
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
      </div>

      {(meta?.meet_mind_enabled || initial.videoMeeting) && (
        <div className="flex items-start gap-2">
          <Controller
            control={control}
            name="videoMeeting"
            render={({ field }) => (
              <Switch id="ev-meeting" className="mt-0.5" checked={field.value} onCheckedChange={field.onChange} />
            )}
          />
          <div>
            <Label htmlFor="ev-meeting">
              <Video className="size-4" /> Meet Mind meeting
            </Label>
            <p className="text-xs text-muted-foreground">
              Adds a join link to the event and its invitations. You&apos;re the host.
            </p>
          </div>
        </div>
      )}

      <FormField label="Location" htmlFor="ev-location" error={errors.location?.message}>
        <Input id="ev-location" placeholder="Add a location or meeting link" {...register("location")} />
      </FormField>

      {ownCalendar ? (
      <FormField label="Reminders" error={errors.reminders?.message}>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Reminders">
          {REMINDER_OPTIONS.map((o) => {
            const active = reminders.includes(o.value);
            return (
              <button
                key={o.value}
                type="button"
                aria-pressed={active}
                onClick={() => toggleReminder(o.value)}
                className={cn(
                  "rounded-full border px-2.5 py-1 text-xs transition-colors",
                  active ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                )}
              >
                {o.label}
              </button>
            );
          })}
        </div>
      </FormField>
      ) : (
        <p className="text-xs text-muted-foreground">
          This calendar belongs to someone else: its reminders go to the owner.
        </p>
      )}

      <FormField label="Attendees" error={errors.attendees?.find?.((a) => a?.email)?.email?.message}>
        <div className="flex gap-2">
          <Input
            type="email"
            aria-label="Attendee email"
            placeholder="name@example.com"
            value={attendeeInput}
            onChange={(e) => setAttendeeInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addAttendee();
              }
            }}
          />
          <Button type="button" variant="outline" onClick={addAttendee}>
            <Plus /> Add
          </Button>
        </div>
        {attendees.fields.length > 0 && (
          <ul className="mt-1 flex flex-wrap gap-1.5">
            {attendees.fields.map((a, i) => (
              <li key={a.id} className="flex items-center gap-1 rounded-full bg-muted py-0.5 pr-1 pl-2.5 text-xs">
                {a.email}
                <button type="button" aria-label={`Remove ${a.email}`} className="rounded-full p-0.5 hover:bg-background" onClick={() => attendees.remove(i)}>
                  <X className="size-3" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-muted-foreground">
          People you add are invited when you save: the event appears in their My Calendar
          {meta?.email_enabled ? ", or they get an e-mail." : "."}
        </p>
      </FormField>

      <FormField label="Description" htmlFor="ev-desc" error={errors.description?.message}>
        <Textarea id="ev-desc" rows={3} placeholder="Add notes, agenda…" {...register("description")} />
      </FormField>

      {formError && (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {formError}
        </p>
      )}

      <DialogFooter>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" disabled={formState.isSubmitting}>
          {formState.isSubmitting ? "Saving…" : target ? "Save changes" : "Create event"}
        </Button>
      </DialogFooter>
    </form>
  );
}
