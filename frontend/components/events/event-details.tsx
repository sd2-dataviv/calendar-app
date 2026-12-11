"use client";

import { Bell, CalendarDays, Clock, MapPin, Pencil, Tag, Trash2, Users } from "lucide-react";

import { ColorDot } from "@/components/common/color-dot";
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
import { useDeleteEvent } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { formatEventWhen, reminderLabel } from "@/lib/datetime";
import type { CalendarEvent } from "@/types";

export function EventDetails({
  event,
  onOpenChange,
  onEdit,
}: {
  event: CalendarEvent | null;
  onOpenChange: (open: boolean) => void;
  onEdit: (event: CalendarEvent) => void;
}) {
  const { prefs } = useAuth();
  const del = useDeleteEvent();
  const color = event?.category?.color ?? event?.calendar.color ?? "#6366f1";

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
              {event.status !== "confirmed" && (
                <div>
                  <Badge variant={event.status === "cancelled" ? "destructive" : "secondary"} className="capitalize">
                    {event.status}
                  </Badge>
                </div>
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
              </Row>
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
                      </li>
                    ))}
                  </ul>
                </Row>
              )}
              {event.description && (
                <p className="rounded-md bg-muted/60 p-3 whitespace-pre-wrap text-muted-foreground">{event.description}</p>
              )}
            </div>

            <DialogFooter className="gap-2 sm:justify-between">
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button variant="destructive">
                    <Trash2 /> Delete
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Delete this event?</AlertDialogTitle>
                    <AlertDialogDescription>
                      &ldquo;{event.title}&rdquo; and its reminders will be permanently removed.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction
                      onClick={() => del.mutate(event.id, { onSuccess: () => onOpenChange(false) })}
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
