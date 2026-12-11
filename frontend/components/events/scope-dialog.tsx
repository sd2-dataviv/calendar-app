"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import type { RecurrenceScope } from "@/types";

export type ScopeAction = "edit" | "move" | "delete";

const TITLES: Record<ScopeAction, string> = {
  edit: "Save recurring event",
  move: "Move recurring event",
  delete: "Delete recurring event",
};

const OPTIONS: { value: RecurrenceScope; label: string }[] = [
  { value: "this", label: "This event" },
  { value: "following", label: "This and following events" },
  { value: "all", label: "All events" },
];

export function ScopeDialog({
  action,
  onResolve,
}: {
  /** null = closed */
  action: ScopeAction | null;
  onResolve: (scope: RecurrenceScope | null) => void;
}) {
  return (
    <Dialog open={!!action} onOpenChange={(o) => !o && onResolve(null)}>
      <DialogContent className="sm:max-w-sm">
        {action && <ScopeForm key={action} action={action} onResolve={onResolve} />}
      </DialogContent>
    </Dialog>
  );
}

function ScopeForm({ action, onResolve }: { action: ScopeAction; onResolve: (scope: RecurrenceScope | null) => void }) {
  const [scope, setScope] = useState<RecurrenceScope>("this");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onResolve(scope);
      }}
      className="grid gap-4"
    >
      <DialogHeader>
        <DialogTitle>{TITLES[action]}</DialogTitle>
        <DialogDescription>This event is part of a series. Apply the change to:</DialogDescription>
      </DialogHeader>
      <div role="radiogroup" aria-label="Apply to" className="grid gap-1.5">
        {OPTIONS.map((o) => (
          <label
            key={o.value}
            className={cn(
              "flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 text-sm transition-colors",
              scope === o.value ? "border-primary bg-primary/5" : "hover:bg-muted",
            )}
          >
            <input
              type="radio"
              name="scope"
              value={o.value}
              checked={scope === o.value}
              onChange={() => setScope(o.value)}
              className="accent-primary"
            />
            {o.label}
          </label>
        ))}
      </div>
      <DialogFooter>
        <Button type="button" variant="ghost" onClick={() => onResolve(null)}>
          Cancel
        </Button>
        <Button type="submit" variant={action === "delete" ? "destructive" : "default"} autoFocus>
          {action === "delete" ? "Delete" : "OK"}
        </Button>
      </DialogFooter>
    </form>
  );
}
