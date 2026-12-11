"use client";

import { Suspense } from "react";

import { CalendarView } from "@/components/calendar/calendar-view";
import { Skeleton } from "@/components/ui/skeleton";

export default function CalendarPage() {
  return (
    <div className="h-[calc(100vh-5.5rem)] min-h-[560px] lg:h-[calc(100vh-6.5rem)]">
      <Suspense fallback={<Skeleton className="h-full w-full" />}>
        <CalendarView />
      </Suspense>
    </div>
  );
}
