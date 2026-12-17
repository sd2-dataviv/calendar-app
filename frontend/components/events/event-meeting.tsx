"use client";

import { Check, Copy, HelpCircle, RefreshCw, Video, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useAddMeeting, useRespond } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { canEdit } from "@/lib/access";
import { formatEventWhen } from "@/lib/datetime";
import { isLongerThanMeeting, invitationText } from "@/lib/meeting";
import type { AttendeeStatus, CalendarEvent } from "@/types";

export const ANSWER_LABEL: Record<AttendeeStatus, string> = {
  needs_action: "No reply yet",
  accepted: "Accepted",
  declined: "Declined",
  tentative: "Maybe",
};

async function copy(text: string, done: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(done);
  } catch {
    toast.error("Your browser blocked copying. Select the text and copy it yourself.");
  }
}

/** Join button, code and invitation text; for the organizer, creating or replacing the meeting. */
export function MeetingSection({ event, onChanged }: { event: CalendarEvent; onChanged: (e: CalendarEvent) => void }) {
  const { prefs } = useAuth();
  const add = useAddMeeting();
  const editable = canEdit(event);
  const [now] = useState(() => Date.now());
  const over = Date.parse(event.end_at) < now;
  const { meeting } = event;

  const create = () =>
    add.mutate(event, {
      onSuccess: (updated) => {
        if (meeting) {
          const same = updated.meeting?.join_code === meeting.join_code;
          toast.success(same ? "This meeting's link still works" : "New meeting link created");
        }
        onChanged(updated);
      },
    });

  if (!event.video_meeting) return null;
  if (!meeting) {
    if (over) return null;
    return (
      <div className="grid gap-2 rounded-md border p-3 text-sm">
        <p className="flex items-center gap-2 font-medium">
          <Video className="size-4" /> Meet Mind meeting
        </p>
        {editable ? (
          <>
            <p className="text-muted-foreground">
              {event.is_recurring
                ? "Each date of a repeating event gets its own meeting. This one doesn't have a link yet."
                : "The meeting link hasn't been created yet."}
            </p>
            <Button size="sm" className="w-fit" onClick={create} disabled={add.isPending}>
              <Video /> {add.isPending ? "Creating…" : "Create meeting link"}
            </Button>
          </>
        ) : (
          <p className="text-muted-foreground">The organizer hasn&apos;t created the link for this date yet.</p>
        )}
      </div>
    );
  }
  return (
    <div className="grid gap-2 rounded-md border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Button asChild size="sm">
          <a href={meeting.join_url} target="_blank" rel="noopener noreferrer">
            <Video /> Join meeting
          </a>
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() =>
            copy(invitationText(event, formatEventWhen(event, prefs.timezone, prefs.time_format), prefs.timezone), "Invitation copied")
          }
        >
          <Copy /> Copy invitation
        </Button>
        {editable && !over && (
          <Button
            size="sm"
            variant="ghost"
            onClick={create}
            disabled={add.isPending}
            title="A meeting can be used once. If this one has ended, this makes a new link."
          >
            <RefreshCw /> {add.isPending ? "Checking…" : "Renew link"}
          </Button>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        Meet Mind · code <span className="font-mono text-foreground">{meeting.join_code}</span>
        {editable ? " · You let guests in from the meeting's waiting room." : ""}
      </p>
      {isLongerThanMeeting(event) && (
        <p className="text-xs text-amber-600 dark:text-amber-400">
          Meet Mind ends meetings after {meeting.time_limit_minutes} minutes, and this event is longer.
        </p>
      )}
    </div>
  );
}

const ANSWERS = [
  { status: "accepted", label: "Yes", icon: Check },
  { status: "tentative", label: "Maybe", icon: HelpCircle },
  { status: "declined", label: "No", icon: X },
] as const;

/** "Going?" for someone who was invited. */
export function ResponseButtons({ event, onChanged }: { event: CalendarEvent; onChanged: (e: CalendarEvent) => void }) {
  const respond = useRespond();
  if (!event.my_response) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium">Going?</span>
      <div className="flex gap-1" role="group" aria-label="Your reply">
        {ANSWERS.map(({ status, label, icon: Icon }) => (
          <Button
            key={status}
            size="sm"
            variant={event.my_response === status ? "default" : "outline"}
            aria-pressed={event.my_response === status}
            disabled={respond.isPending}
            onClick={() =>
              respond.mutate(
                { event, status },
                { onSuccess: (r) => onChanged({ ...event, my_response: r.my_response, attendees: r.attendees }) },
              )
            }
          >
            <Icon /> {label}
          </Button>
        ))}
      </div>
      {event.is_recurring && event.id === event.recurring_event_id && (
        <span className="text-xs text-muted-foreground">Your reply covers every date.</span>
      )}
    </div>
  );
}
