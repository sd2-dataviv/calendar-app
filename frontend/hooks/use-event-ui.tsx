"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import type { EventDefaults } from "@/components/events/event-form";
import { EventDetails } from "@/components/events/event-details";
import { EventModal } from "@/components/events/event-modal";
import { errorMessage } from "@/lib/api";
import { eventService } from "@/services";
import type { CalendarEvent } from "@/types";

interface EventUiValue {
  openCreate: (defaults?: EventDefaults) => void;
  openEdit: (event: CalendarEvent) => void;
  openDetails: (eventOrId: CalendarEvent | string) => void;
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
  const openDetails = useCallback(async (eventOrId: CalendarEvent | string) => {
    if (typeof eventOrId !== "string") return setDetails(eventOrId);
    try {
      setDetails(await eventService.get(eventOrId));
    } catch (e) {
      toast.error(errorMessage(e, "Event not found"));
    }
  }, []);

  const value = useMemo(
    () => ({ openCreate, openEdit, openDetails, hiddenCalendars, toggleCalendar, showAllCalendars }),
    [openCreate, openEdit, openDetails, hiddenCalendars, toggleCalendar, showAllCalendars],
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
      <EventDetails event={details} onOpenChange={(o) => !o && setDetails(null)} onEdit={openEdit} />
    </EventUiContext.Provider>
  );
}

export function useEventUi() {
  const ctx = useContext(EventUiContext);
  if (!ctx) throw new Error("useEventUi must be used inside <EventUiProvider>");
  return ctx;
}
