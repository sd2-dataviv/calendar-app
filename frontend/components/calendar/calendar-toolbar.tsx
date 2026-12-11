"use client";

import { ChevronLeft, ChevronRight, Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { CalendarType, CalendarViewName } from "@/types";

export const VIEW_LABELS: Record<CalendarViewName, string> = { day: "Day", week: "Week", month: "Month", year: "Year" };

export function CalendarToolbar({
  title,
  view,
  type,
  onPrev,
  onNext,
  onToday,
  onViewChange,
  onTypeChange,
  onCreate,
}: {
  title: string;
  view: CalendarViewName;
  type: CalendarType | null;
  onPrev: () => void;
  onNext: () => void;
  onToday: () => void;
  onViewChange: (v: CalendarViewName) => void;
  onTypeChange: (t: CalendarType | null) => void;
  onCreate: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex items-center gap-1">
        <Button variant="outline" onClick={onToday}>
          Today
        </Button>
        <Button variant="ghost" size="icon" aria-label="Previous" onClick={onPrev}>
          <ChevronLeft />
        </Button>
        <Button variant="ghost" size="icon" aria-label="Next" onClick={onNext}>
          <ChevronRight />
        </Button>
      </div>
      <h1 className="min-w-0 flex-1 truncate text-lg font-semibold tracking-tight sm:text-xl" aria-live="polite">
        {title}
      </h1>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        value={type ?? "all"}
        onValueChange={(v) => v && onTypeChange(v === "all" ? null : (v as CalendarType))}
        aria-label="Calendar type"
      >
        <ToggleGroupItem value="all">All</ToggleGroupItem>
        <ToggleGroupItem value="personal">Personal</ToggleGroupItem>
        <ToggleGroupItem value="professional">Professional</ToggleGroupItem>
      </ToggleGroup>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        value={view}
        onValueChange={(v) => v && onViewChange(v as CalendarViewName)}
        aria-label="Calendar view"
      >
        {(Object.keys(VIEW_LABELS) as CalendarViewName[]).map((v) => (
          <ToggleGroupItem key={v} value={v}>
            {VIEW_LABELS[v]}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <Button onClick={onCreate} className="hidden sm:inline-flex">
        <Plus /> New
      </Button>
    </div>
  );
}
