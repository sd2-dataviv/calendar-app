"use client";

import { Bell, CalendarDays, Clock, Lock, MapPin, Pencil, Repeat, Tag, Trash2, Users } from "lucide-react";
import { useState } from "react";

import { ColorDot } from "@/components/common/color-dot";
import { ANSWER_LABEL, MeetingSection, ResponseButtons } from "@/components/events/event-meeting";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useCalendars, useDeleteEvent } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { canEdit, ROLE_LABEL } from "@/lib/access";
import { allDayRange, formatEventWhen, reminderLabel, utcToLocalParts } from "@/lib/datetime";
import { describeRule, isOccurrence } from "@/lib/recurrence";
import type { CalendarEvent } from "@/types";

/** "Weekly on Mon, Wed, until 5 Mar 2027" for an event, in its own zone. */
export function eventRecurrenceText(event: CalendarEvent): string {
  const startDate = event.all_day ? allDayRange(event).startDate : utcToLocalParts(event.start_at, event.timezone).date;
  return describeRule(event.rrule, { startDate, tz: event.all_day ? "UTC" : event.timezone });
}

export function EventDetails({
  event,
  onOpenChange,
  onEdit,
  onChanged,
}: {
  event: CalendarEvent | null;
  /** The shown event changed (a reply, a new meeting link). */
  onChanged: (event: CalendarEvent) => void;
  onOpenChange: (open: boolean) => void;
  onEdit: (event: CalendarEvent) => void;
}) {
  const { prefs } = useAuth();
  const { askScope } = useEventUi();
  const del = useDeleteEvent();
  const { data: calendars = [] } = useCalendars();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const color = event?.category?.color ?? event?.calendar.color ?? "#6366f1";
  const owner = event ? calendars.find((c) => c.id === event.calendar_id)?.owner : null;
  const editable = canEdit(event);

  return (
    <Dialog open={!!event} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        {event && (
          <>
            <DialogHeader>
              <div className="flex items-start gap-3">
                <span className="mt-1.5 size-3.5 shrink-0 rounded" style={{ backgroundColor: color }} />
                <div className="min-w-0 space-y-1">
                  <DialogTitle className={event.status === "cancelled" ? "line-through" : undefined}>{event.title}</DialogTitle>
                  <DialogDescription className="flex items-center gap-1.5">
                    <Clock className="size-3.5" /> {formatEventWhen(event, prefs.timezone, prefs.time_format)}
                  </DialogDescription>
                </div>
              </div>
            </DialogHeader>

            <div className="grid gap-3 text-sm">
              <ResponseButtons event={event} onChanged={onChanged} />
              <MeetingSection event={event} onChanged={onChanged} />
              {event.status !== "confirmed" && (
                <div>
                  <Badge variant={event.status === "cancelled" ? "destructive" : "secondary"} className="capitalize">
                    {event.status}
                  </Badge>
                </div>
              )}
              {event.is_recurring && event.rrule && (
                <Row icon={Repeat}>
                  <span>{eventRecurrenceText(event)}</span>
                  {event.recurring_event_id && event.id !== event.recurring_event_id && (
                    <span className="block text-xs text-muted-foreground">This occurrence was edited individually.</span>
                  )}
                </Row>
              )}
              {event.location && (
                <Row icon={MapPin}>
                  <span className="break-words">{event.location}</span>
                </Row>
              )}
              <Row icon={CalendarDays}>
                <span className="flex items-center gap-1.5">
                  <ColorDot color={event.calendar.color} /> {event.calendar.name}
                  <span className="text-muted-foreground capitalize">· {event.calendar.type}</span>
                </span>
                {event.organizer && (
                  <span className="block text-xs text-muted-foreground">
                    Invited by {event.organizer.full_name} ({event.organizer.email})
                  </span>
                )}
                {owner && !event.organizer && (
                  <span className="block text-xs text-muted-foreground">
                    Shared by {owner.full_name} · {ROLE_LABEL[event.access]}
                  </span>
                )}
              </Row>
              {event.access === "free_busy" && (
                <Row icon={Lock}>
                  <span className="text-muted-foreground">Details are private: you can only see that this time is busy.</span>
                </Row>
              )}
              {event.category && (
                <Row icon={Tag}>
                  <span className="flex items-center gap-1.5">
                    <ColorDot color={event.category.color} /> {event.category.name}
                  </span>
                </Row>
              )}
              {event.reminders.length > 0 && (
                <Row icon={Bell}>{event.reminders.map((r) => reminderLabel(r.minutes_before)).join(", ")}</Row>
              )}
              {event.attendees.length > 0 && (
                <Row icon={Users}>
                  <ul className="space-y-0.5">
                    {event.attendees.map((a) => (
                      <li key={a.email}>
                        {a.name ? `${a.name} <${a.email}>` : a.email}
                        <span className="text-xs text-muted-foreground">
                          {(a.invited || a.response_status !== "needs_action") && ` · ${ANSWER_LABEL[a.response_status]}`}
                          {editable && a.invited && !a.invited_via && " · not in My Calendar yet, so send them the invitation"}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Row>
              )}
              {event.description && (
                <p className="rounded-md bg-muted/60 p-3 whitespace-pre-wrap text-muted-foreground">{event.description}</p>
              )}
            </div>

            {editable && (
            <DialogFooter className="gap-2 sm:justify-between">
              <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
                <AlertDialogTrigger asChild>
                  <Button
                    variant="destructive"
                    onClick={async (e) => {
                      if (!isOccurrence(event)) return; // single events / whole series confirm in the alert dialog
                      e.preventDefault();
                      const scope = await askScope("delete");
                      if (scope) del.mutate({ event, scope }, { onSuccess: () => onOpenChange(false) });
                    }}
                  >
                    <Trash2 /> Delete
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Delete this event?</AlertDialogTitle>
                    <AlertDialogDescription>
                      &ldquo;{event.title}&rdquo;{event.is_recurring ? " and every occurrence in the series" : ""} will be
                      permanently removed, along with reminders.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction
                      onClick={() => del.mutate({ event }, { onSuccess: () => onOpenChange(false) })}
                    >
                      Delete
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
              <Button onClick={() => onEdit(event)}>
                <Pencil /> Edit
              </Button>
            </DialogFooter>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Row({ icon: Icon, children }: { icon: React.ComponentType<{ className?: string }>; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
