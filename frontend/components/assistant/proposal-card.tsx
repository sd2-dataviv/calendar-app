"use client";

import { AlertTriangle, ArrowRight, CalendarPlus, Check, CheckSquare, Clock, MoveRight, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useSaveEvent, useSaveTask } from "@/hooks/queries";
import { errorMessage } from "@/lib/api";
import { eventToPayload } from "@/lib/event-actions";
import { isOccurrence } from "@/lib/recurrence";
import type { AssistantProposal } from "@/types";

export type ProposalState = "pending" | "applied" | "dismissed";

const KIND = {
  create_event: { icon: CalendarPlus, label: "New event", action: "Add to calendar" },
  reschedule_event: { icon: MoveRight, label: "Move event", action: "Move it" },
  create_task: { icon: CheckSquare, label: "New task", action: "Add task" },
} as const;

/** A change the assistant drafted. Nothing is saved until the user confirms it here. */
export function ProposalCard({
  proposal,
  state,
  onState,
}: {
  proposal: AssistantProposal;
  state: ProposalState;
  onState: (s: ProposalState) => void;
}) {
  const saveEvent = useSaveEvent();
  const saveTask = useSaveTask();
  const [busy, setBusy] = useState(false);
  const meta = KIND[proposal.kind];
  const Icon = meta.icon;

  const apply = async () => {
    setBusy(true);
    try {
      if (proposal.kind === "create_event") {
        await saveEvent.mutateAsync({ data: proposal.event, message: `Added “${proposal.title}”` });
      } else if (proposal.kind === "reschedule_event") {
        const t = proposal.target;
        await saveEvent.mutateAsync({
          target: t,
          data: { ...eventToPayload(t), start_at: proposal.start_at, end_at: proposal.end_at, all_day: false },
          scope: isOccurrence(t) ? "this" : undefined,
          message: `Moved “${proposal.title}”`,
        });
      } else {
        await saveTask.mutateAsync({ data: proposal.task });
      }
      onState("applied");
    } catch (e) {
      toast.error(errorMessage(e, "Couldn't apply this change"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="grid gap-2 rounded-lg border bg-card p-3 text-sm shadow-xs data-[state=dismissed]:opacity-60"
      data-state={state}
      aria-label={`${meta.label}: ${proposal.title}`}
    >
      <div className="flex items-start gap-2">
        <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <p className="text-xs text-muted-foreground">{meta.label}</p>
          <p className="font-medium break-words">{proposal.title}</p>
          <p className="flex flex-wrap items-center gap-1 text-muted-foreground">
            <Clock className="size-3.5" />
            {proposal.kind === "reschedule_event" ? (
              <>
                <span className="line-through">{proposal.previous_when}</span>
                <ArrowRight className="size-3.5" />
                <span className="text-foreground">{proposal.when}</span>
              </>
            ) : (
              proposal.when
            )}
          </p>
          {"calendar" in proposal && proposal.calendar && (
            <p className="text-xs text-muted-foreground">Calendar: {proposal.calendar}</p>
          )}
          {proposal.kind === "create_event" && proposal.event.location && (
            <p className="text-xs text-muted-foreground">Where: {proposal.event.location}</p>
          )}
          {proposal.kind === "create_event" && proposal.event.video_meeting && (
            <p className="text-xs text-muted-foreground">With a Meet Mind meeting</p>
          )}
          {proposal.kind === "create_event" && !!proposal.event.attendees?.length && (
            <p className="text-xs break-words text-muted-foreground">
              Will invite: {proposal.event.attendees.map((a) => a.email).join(", ")}
            </p>
          )}
          {proposal.kind === "create_event" && proposal.event.rrule && (
            <p className="text-xs text-muted-foreground">Repeats ({proposal.event.rrule})</p>
          )}
        </div>
      </div>
      {proposal.conflicts.length > 0 && (
        <p className="flex items-start gap-1.5 rounded-md bg-amber-500/10 px-2 py-1.5 text-xs">
          <AlertTriangle className="mt-px size-3.5 shrink-0 text-amber-600 dark:text-amber-400" />
          Overlaps {proposal.conflicts.map((c) => `“${c.title}”`).join(", ")}
        </p>
      )}
      {state === "pending" ? (
        <div className="flex gap-2">
          <Button size="sm" onClick={apply} disabled={busy}>
            <Check /> {busy ? "Saving…" : meta.action}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => onState("dismissed")} disabled={busy}>
            <X /> Dismiss
          </Button>
        </div>
      ) : (
        <p className="text-xs font-medium text-muted-foreground">
          {state === "applied" ? "✓ Done" : "Dismissed"}
        </p>
      )}
    </div>
  );
}
