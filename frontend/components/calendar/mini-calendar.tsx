"use client";

import { DateTime } from "luxon";
import { useRouter, useSearchParams } from "next/navigation";

import { Calendar } from "@/components/ui/calendar";
import { useAuth } from "@/hooks/use-auth";
import { todayIn } from "@/lib/datetime";

export function MiniCalendar({ onNavigate }: { onNavigate?: () => void }) {
  const { prefs } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const selectedStr = params.get("date");
  const today = DateTime.fromISO(todayIn(prefs.timezone)).toJSDate();
  const selected = selectedStr ? DateTime.fromISO(selectedStr).toJSDate() : today;

  return (
    <Calendar
      mode="single"
      required
      selected={selected}
      defaultMonth={selected}
      today={today}
      weekStartsOn={prefs.week_start === 1 ? 1 : 0}
      onSelect={(d) => {
        if (!d) return;
        const next = new URLSearchParams(params.toString());
        next.set("date", DateTime.fromJSDate(d).toISODate()!);
        router.push(`/dashboard/calendar?${next.toString()}`);
        onNavigate?.();
      }}
      className="w-full p-0 [--cell-size:--spacing(7.5)]"
    />
  );
}
