"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import type { EventDefaults } from "@/components/events/event-form";
import { EventDetails } from "@/components/events/event-details";
import { EventModal } from "@/components/events/event-modal";
import { ScopeDialog, type ScopeAction } from "@/components/events/scope-dialog";
import { errorMessage } from "@/lib/api";
import { occurrenceKey } from "@/lib/recurrence";
import { eventService } from "@/services";
import type { CalendarEvent, RecurrenceScope } from "@/types";

/** A generated occurrence of a series master, shaped like the API's expanded instances. */
export function occurrenceOf(master: CalendarEvent, start: string): CalendarEvent {
  const duration = Date.parse(master.end_at) - Date.parse(master.start_at);
  const startIso = new Date(Date.parse(start)).toISOString().replace(".000Z", "Z");
  return {
    ...master,
    start_at: startIso,
    end_at: new Date(Date.parse(start) + duration).toISOString().replace(".000Z", "Z"),
    occurrence_id: `${master.id}:${occurrenceKey(startIso)}`,
    recurring_event_id: master.id,
    original_start_at: startIso,
  };
}

interface EventUiValue {
  openCreate: (defaults?: EventDefaults) => void;
  openEdit: (event: CalendarEvent) => void;
  /** Show an event; given an id (e.g. from a notification) it is fetched, optionally at one occurrence. */
  openDetails: (eventOrId: CalendarEvent | string, occurrenceStart?: string | null) => void;
  /** Ask which part of a recurring series a change applies to. Resolves null if cancelled. */
  askScope: (action: ScopeAction) => Promise<RecurrenceScope | null>;
  hiddenCalendars: Set<string>;
  toggleCalendar: (id: string) => void;
  showAllCalendars: () => void;
}

const EventUiContext = createContext<EventUiValue | null>(null);
const HIDDEN_KEY = "mycal.hiddenCalendars";

export function EventUiProvider({ children }: { children: React.ReactNode }) {
  const [modal, setModal] = useState<{ open: boolean; event?: CalendarEvent | null; defaults?: EventDefaults }>({
    open: false,
  });
  const [details, setDetails] = useState<CalendarEvent | null>(null);
  const [hiddenCalendars, setHidden] = useState<Set<string>>(new Set());
  const [scopeAction, setScopeAction] = useState<ScopeAction | null>(null);
  const scopeResolver = useRef<((s: RecurrenceScope | null) => void) | null>(null);

  const askScope = useCallback((action: ScopeAction) => {
    scopeResolver.current?.(null); // a newer prompt supersedes an unanswered one
    setScopeAction(action);
    return new Promise<RecurrenceScope | null>((resolve) => {
      scopeResolver.current = resolve;
    });
  }, []);
  const resolveScope = useCallback((scope: RecurrenceScope | null) => {
    scopeResolver.current?.(scope);
    scopeResolver.current = null;
    setScopeAction(null);
  }, []);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(HIDDEN_KEY);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- hydrate from localStorage after mount
      if (raw) setHidden(new Set(JSON.parse(raw) as string[]));
    } catch {
      /* ignore */
    }
  }, []);

  const toggleCalendar = useCallback((id: string) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      localStorage.setItem(HIDDEN_KEY, JSON.stringify([...next]));
      return next;
    });
  }, []);

  const showAllCalendars = useCallback(() => {
    setHidden(new Set());
    localStorage.removeItem(HIDDEN_KEY);
  }, []);

  const openCreate = useCallback((defaults?: EventDefaults) => setModal({ open: true, event: null, defaults }), []);
  const openEdit = useCallback((event: CalendarEvent) => {
    setDetails(null);
    setModal({ open: true, event });
  }, []);
  const openDetails = useCallback(async (eventOrId: CalendarEvent | string, occurrenceStart?: string | null) => {
    if (typeof eventOrId !== "string") return setDetails(eventOrId);
    try {
      const ev = await eventService.get(eventOrId);
      const isMaster = ev.is_recurring && !ev.recurring_event_id;
      if (!isMaster || !occurrenceStart) return setDetails(ev);
      const key = occurrenceKey(occurrenceOf(ev, occurrenceStart).start_at);
      // The date may have been removed from the series since the notification: show the series then.
      setDetails(await eventService.getOccurrence(ev.id, key).catch(() => ev));
    } catch (e) {
      toast.error(errorMessage(e, "Event not found"));
    }
  }, []);

  const value = useMemo(
    () => ({ openCreate, openEdit, openDetails, askScope, hiddenCalendars, toggleCalendar, showAllCalendars }),
    [openCreate, openEdit, openDetails, askScope, hiddenCalendars, toggleCalendar, showAllCalendars],
  );

  return (
    <EventUiContext.Provider value={value}>
      {children}
      <EventModal
        open={modal.open}
        event={modal.event}
        defaults={modal.defaults}
        onOpenChange={(open) => setModal((m) => ({ ...m, open }))}
      />
      <EventDetails event={details} onOpenChange={(o) => !o && setDetails(null)} onEdit={openEdit} onChanged={setDetails} />
      <ScopeDialog action={scopeAction} onResolve={resolveScope} />
    </EventUiContext.Provider>
  );
}

export function useEventUi() {
  const ctx = useContext(EventUiContext);
  if (!ctx) throw new Error("useEventUi must be used inside <EventUiProvider>");
  return ctx;
}
