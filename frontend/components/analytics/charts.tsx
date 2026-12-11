"use client";

import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { useState } from "react";

import { cn } from "@/lib/utils";

/** "1.5 h", "45 min", "0 h". */
export function formatHours(h: number): string {
  if (h > 0 && h < 1) return `${Math.round(h * 60)} min`;
  return `${Number.isInteger(h) ? h : h.toFixed(1)} h`;
}

/** Round up to 1, 2 or 5 x 10^n, so gridlines land on readable values. */
export function niceMax(v: number): number {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 5, 10]) if (v <= m * p) return m * p;
  return 10 * p;
}

export function StatTile({
  label,
  value,
  current,
  previous,
  unit = "",
  hint,
}: {
  label: string;
  value: string;
  current: number;
  previous: number;
  unit?: string;
  hint?: string;
}) {
  const diff = Math.round((current - previous) * 10) / 10;
  const Icon = diff > 0 ? ArrowUpRight : diff < 0 ? ArrowDownRight : Minus;
  return (
    <div className="rounded-xl border bg-card p-4 shadow-xs">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="mt-1 text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
      <p className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
        <Icon className="size-3.5" aria-hidden />
        {diff === 0
          ? "Same as the previous period"
          : `${diff > 0 ? "+" : "−"}${Math.abs(diff)}${unit} vs. previous period`}
      </p>
      {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export interface Series {
  key: string;
  label: string;
  /** CSS color (a token such as var(--series-1)). */
  color: string;
}

export interface BarDatum {
  label: string;
  /** Long label for the tooltip. */
  title: string;
  values: Record<string, number>;
}

/** Vertical (optionally stacked) bars with a hover / focus tooltip. One y-axis, in hours. */
export function BarChart({
  data,
  series,
  height = 180,
  ariaLabel,
  labelEvery = 1,
}: {
  data: BarDatum[];
  series: Series[];
  height?: number;
  ariaLabel: string;
  labelEvery?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const totals = data.map((d) => series.reduce((sum, s) => sum + (d.values[s.key] ?? 0), 0));
  const max = niceMax(Math.max(...totals, 0));
  const ticks = [max, max / 2, 0];

  return (
    <div className="grid gap-2">
      {series.length > 1 && (
        <ul className="flex flex-wrap gap-4 text-xs text-muted-foreground" aria-label="Legend">
          {series.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-sm" style={{ backgroundColor: s.color }} aria-hidden />
              {s.label}
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2" role="img" aria-label={ariaLabel}>
        <div className="flex flex-col justify-between text-right text-[11px] text-muted-foreground tabular-nums" style={{ height }}>
          {ticks.map((t) => (
            <span key={t} className="-translate-y-1/2 leading-none first:translate-y-0 last:translate-y-0">
              {formatHours(t)}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1">
          <div className="pointer-events-none absolute inset-x-0 top-0 flex flex-col justify-between" style={{ height }}>
            {ticks.map((t) => (
              <div key={t} className={cn("border-t", t === 0 ? "border-border" : "border-dashed border-border/60")} />
            ))}
          </div>
          <div className="relative flex items-end gap-[2px]" style={{ height }}>
            {data.map((d, i) => {
              const visible = series.filter((s) => (d.values[s.key] ?? 0) > 0);
              const top = visible[visible.length - 1]?.key;
              return (
                <div
                  key={d.label + i}
                  className={cn(
                    "relative flex h-full flex-1 cursor-default flex-col-reverse items-stretch justify-start rounded outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    hover === i && "bg-muted/60",
                  )}
                  tabIndex={0}
                  aria-label={`${d.title}: ${series.map((s) => `${s.label} ${formatHours(d.values[s.key] ?? 0)}`).join(", ")}`}
                  onMouseEnter={() => setHover(i)}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                >
                  {series.map((s) => {
                    const v = d.values[s.key] ?? 0;
                    if (v <= 0) return null;
                    return (
                      <div
                        key={s.key}
                        className={cn("mx-auto w-full max-w-8 border-t-2 border-card first:border-t-0", s.key === top && "rounded-t")}
                        style={{ height: `${(v / max) * 100}%`, backgroundColor: s.color }}
                      />
                    );
                  })}
                  {hover === i && (
                    <div className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1 w-max -translate-x-1/2 rounded-md border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md">
                      <p className="font-medium">{d.title}</p>
                      {series.map((s) => (
                        <p key={s.key} className="flex items-center gap-1.5 tabular-nums">
                          <span className="size-2 rounded-sm" style={{ backgroundColor: s.color }} aria-hidden />
                          {s.label}: {formatHours(d.values[s.key] ?? 0)}
                        </p>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
          <div className="mt-1 flex gap-[2px] text-[11px] text-muted-foreground">
            {data.map((d, i) => (
              <span key={d.label + i} className="flex-1 truncate text-center">
                {i % labelEvery === 0 ? d.label : ""}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

/** Ranked horizontal bars, each in its entity's own color, with direct labels. */
export function BreakdownList({
  items,
  empty,
}: {
  items: { key: string; name: string; color: string; hours: number; events: number }[];
  empty: string;
}) {
  if (!items.length) return <p className="text-sm text-muted-foreground">{empty}</p>;
  const max = Math.max(...items.map((i) => i.hours), 0.01);
  const total = items.reduce((s, i) => s + i.hours, 0) || 1;
  return (
    <ul className="grid gap-3">
      {items.map((i) => (
        <li key={i.key} className="grid gap-1" title={`${i.name}: ${formatHours(i.hours)} across ${i.events} event${i.events === 1 ? "" : "s"}`}>
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: i.color }} aria-hidden />
              <span className="truncate">{i.name}</span>
            </span>
            <span className="shrink-0 text-muted-foreground tabular-nums">
              {formatHours(i.hours)} · {Math.round((i.hours / total) * 100)}%
            </span>
          </div>
          <div className="h-2 rounded-full bg-muted">
            <div className="h-2 rounded-full" style={{ width: `${(i.hours / max) * 100}%`, backgroundColor: i.color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One value against a capacity. */
export function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  const pct = max > 0 ? Math.min(value / max, 1) : 0;
  return (
    <div className="grid gap-1.5">
      <div className="h-3 rounded-full bg-muted" role="meter" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
        <div className="h-3 rounded-full" style={{ width: `${pct * 100}%`, backgroundColor: "var(--series-1)" }} />
      </div>
    </div>
  );
}
