"use client";

import { useState } from "react";

import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import {
  WEEKDAYS,
  buildRule,
  describeRule,
  detectPreset,
  presetLabel,
  presetRule,
  specFromRule,
  weekdayOf,
  weekdayPosition,
  type Freq,
  type RecurrenceSpec,
  type RepeatPreset,
  type Weekday,
} from "@/lib/recurrence";
import { cn } from "@/lib/utils";

const PRESETS: RepeatPreset[] = ["none", "daily", "weekdays", "weekly", "monthly", "yearly", "custom"];
const UNITS: { value: Freq; one: string; many: string }[] = [
  { value: "DAILY", one: "day", many: "days" },
  { value: "WEEKLY", one: "week", many: "weeks" },
  { value: "MONTHLY", one: "month", many: "months" },
  { value: "YEARLY", one: "year", many: "years" },
];
const DAY_LETTER: Record<Weekday, string> = { MO: "M", TU: "T", WE: "W", TH: "T", FR: "F", SA: "S", SU: "S" };
const DAY_NAME: Record<Weekday, string> = {
  MO: "Monday", TU: "Tuesday", WE: "Wednesday", TH: "Thursday", FR: "Friday", SA: "Saturday", SU: "Sunday",
};
const ORDINAL: Record<number, string> = { 1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", [-1]: "last" };

export function RepeatField({
  value,
  onChange,
  startDate,
  tz,
}: {
  value: string;
  onChange: (rule: string) => void;
  /** Local start date (yyyy-MM-dd): anchors presets such as "weekly on <weekday>". */
  startDate: string;
  tz: string;
}) {
  const detected = detectPreset(value, startDate);
  const [customOpen, setCustomOpen] = useState(detected === "custom");
  const preset: RepeatPreset = customOpen ? "custom" : detected;

  const choose = (p: RepeatPreset) => {
    if (p === "custom") {
      setCustomOpen(true);
      if (!value) onChange(buildRule(specFromRule(null, startDate, tz), startDate));
      return;
    }
    setCustomOpen(false);
    onChange(presetRule(p, startDate) ?? "");
  };

  return (
    <div className="grid gap-2">
      <Select value={preset} onValueChange={(v) => choose(v as RepeatPreset)}>
        <SelectTrigger className="w-full" aria-label="Repeat">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {PRESETS.map((p) => (
            <SelectItem key={p} value={p}>
              {presetLabel(p, startDate)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {customOpen && (
        <CustomRepeat
          spec={specFromRule(value, startDate, tz)}
          startDate={startDate}
          onChange={(spec) => onChange(buildRule(spec, startDate))}
        />
      )}
      {value && (
        <p className="text-xs text-muted-foreground" aria-live="polite">
          {describeRule(value, { startDate, tz })}
        </p>
      )}
    </div>
  );
}

function CustomRepeat({
  spec,
  startDate,
  onChange,
}: {
  spec: RecurrenceSpec;
  startDate: string;
  onChange: (spec: RecurrenceSpec) => void;
}) {
  const set = (patch: Partial<RecurrenceSpec>) => onChange({ ...spec, ...patch });
  const toggleDay = (d: Weekday) => {
    const next = spec.byDay.includes(d) ? spec.byDay.filter((x) => x !== d) : [...spec.byDay, d];
    set({ byDay: next.length ? next : [weekdayOf(startDate)] });
  };
  const pos = weekdayPosition(startDate);

  return (
    <fieldset className="grid gap-3 rounded-lg border bg-muted/30 p-3 text-sm">
      <legend className="sr-only">Custom recurrence</legend>
      <div className="flex flex-wrap items-center gap-2">
        <span>Repeat every</span>
        <Input
          type="number"
          min={1}
          max={1000}
          aria-label="Interval"
          className="h-8 w-16"
          value={spec.interval}
          onChange={(e) => set({ interval: Math.max(1, Number(e.target.value) || 1) })}
        />
        <Select value={spec.freq} onValueChange={(v) => set({ freq: v as Freq })}>
          <SelectTrigger size="sm" className="w-28" aria-label="Frequency">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {UNITS.map((u) => (
              <SelectItem key={u.value} value={u.value}>
                {spec.interval === 1 ? u.one : u.many}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {spec.freq === "WEEKLY" && (
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Repeat on">
          <span className="mr-1">On</span>
          {WEEKDAYS.map((d) => {
            const on = spec.byDay.includes(d);
            return (
              <button
                key={d}
                type="button"
                aria-pressed={on}
                aria-label={DAY_NAME[d]}
                title={DAY_NAME[d]}
                onClick={() => toggleDay(d)}
                className={cn(
                  "size-7 rounded-full border text-xs font-medium transition-colors",
                  on ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                )}
              >
                {DAY_LETTER[d]}
              </button>
            );
          })}
        </div>
      )}

      {spec.freq === "MONTHLY" && (
        <Select value={spec.monthlyBy} onValueChange={(v) => set({ monthlyBy: v as "day" | "weekday" })}>
          <SelectTrigger size="sm" className="w-full" aria-label="Monthly on">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="day">Monthly on day {Number(startDate.slice(8, 10))}</SelectItem>
            <SelectItem value="weekday">
              Monthly on the {ORDINAL[pos]} {DAY_NAME[weekdayOf(startDate)]}
            </SelectItem>
          </SelectContent>
        </Select>
      )}

      <div className="grid gap-1.5" role="radiogroup" aria-label="Ends">
        <span>Ends</span>
        <label className="flex items-center gap-2">
          <input type="radio" name="repeat-end" className="accent-primary" checked={spec.end === "never"}
            onChange={() => set({ end: "never" })} />
          Never
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" name="repeat-end" className="accent-primary" checked={spec.end === "until"}
            onChange={() => set({ end: "until" })} />
          On
          <Input
            type="date"
            aria-label="End date"
            className="h-8 w-40"
            min={startDate}
            value={spec.until}
            disabled={spec.end !== "until"}
            onChange={(e) => set({ end: "until", until: e.target.value })}
          />
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" name="repeat-end" className="accent-primary" checked={spec.end === "count"}
            onChange={() => set({ end: "count" })} />
          After
          <Input
            type="number"
            min={1}
            max={1000}
            aria-label="Occurrences"
            className="h-8 w-20"
            value={spec.count}
            disabled={spec.end !== "count"}
            onChange={(e) => set({ end: "count", count: Math.max(1, Number(e.target.value) || 1) })}
          />
          occurrences
        </label>
      </div>
    </fieldset>
  );
}
