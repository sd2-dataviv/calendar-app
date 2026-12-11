"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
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
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useCalendars, useCategories, useSaveEvent } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { ApiError, errorMessage } from "@/lib/api";
import { REMINDER_OPTIONS } from "@/lib/datetime";
import { cn } from "@/lib/utils";
import type { CalendarEvent } from "@/types";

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
  const { data: calendars = [] } = useCalendars();
  const { prefs } = useAuth();
  const tz = prefs.timezone;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{event ? "Edit event" : "New event"}</DialogTitle>
          <DialogDescription>Times are shown in {tz.replace(/_/g, " ")}.</DialogDescription>
        </DialogHeader>
        {open && calendars.length > 0 && (
          <EventForm
            key={event?.id ?? "new"}
            initial={initialEventValues({
              event,
              defaults,
              tz,
              calendars,
              defaultReminder: prefs.default_reminder_minutes,
            })}
            eventId={event?.id}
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
  eventId,
  tz,
  onDone,
}: {
  initial: EventFormValues;
  eventId?: string;
  tz: string;
  onDone: () => void;
}) {
  const { data: calendars = [] } = useCalendars();
  const { data: categories = [] } = useCategories();
  const save = useSaveEvent();
  const [formError, setFormError] = useState<string | null>(null);
  const [attendeeInput, setAttendeeInput] = useState("");

  const form = useForm<EventFormValues>({ resolver: zodResolver(eventFormSchema), defaultValues: initial });
  const { register, control, handleSubmit, setValue, formState } = form;
  const errors = formState.errors;
  const attendees = useFieldArray({ control, name: "attendees" });
  const allDay = useWatch({ control, name: "allDay" });
  const startDate = useWatch({ control, name: "startDate" });
  const reminders = useWatch({ control, name: "reminders" });

  // Keep the end date from falling before the start date.
  useEffect(() => {
    if (form.getValues("endDate") < startDate) setValue("endDate", startDate);
  }, [startDate, form, setValue]);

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
    try {
      await save.mutateAsync({ id: eventId, data: eventFormToPayload(values, tz) });
      onDone();
    } catch (e) {
      setFormError(e instanceof ApiError && e.status === 422 ? errorMessage(e) : errorMessage(e, "Could not save event"));
    }
  });

  return (
    <form onSubmit={onSubmit} className="grid gap-4" noValidate>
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
              <Select value={field.value || NONE} onValueChange={(v) => field.onChange(v === NONE ? "" : v)}>
                <SelectTrigger className="w-full" aria-label="Category">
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

      <FormField label="Location" htmlFor="ev-location" error={errors.location?.message}>
        <Input id="ev-location" placeholder="Add a location or meeting link" {...register("location")} />
      </FormField>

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
          {formState.isSubmitting ? "Saving…" : eventId ? "Save changes" : "Create event"}
        </Button>
      </DialogFooter>
    </form>
  );
}
