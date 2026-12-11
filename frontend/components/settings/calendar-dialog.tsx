"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { FormField } from "@/components/common/form-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { keys } from "@/hooks/queries";
import { errorMessage } from "@/lib/api";
import { calendarService } from "@/services";
import type { CalendarType } from "@/types";

export const PALETTE = ["#4f46e5", "#10b981", "#f59e0b", "#ef4444", "#0ea5e9", "#8b5cf6", "#ec4899", "#64748b"];

export function ColorPicker({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="Color">
      {PALETTE.map((c) => (
        <button
          key={c}
          type="button"
          role="radio"
          aria-checked={value.toLowerCase() === c}
          aria-label={c}
          onClick={() => onChange(c)}
          className="size-6 rounded-full ring-offset-2 ring-offset-background transition aria-checked:ring-2 aria-checked:ring-foreground/60"
          style={{ backgroundColor: c }}
        />
      ))}
      <input
        type="color"
        aria-label="Custom color"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="size-6 cursor-pointer rounded-full border-0 bg-transparent p-0"
      />
    </div>
  );
}

export function CalendarDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [color, setColor] = useState(PALETTE[4]);
  const [type, setType] = useState<CalendarType>("personal");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      await calendarService.create({ name: name.trim(), color, type });
      qc.invalidateQueries({ queryKey: keys.calendars });
      toast.success("Calendar created");
      setName("");
      onOpenChange(false);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>New calendar</DialogTitle>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4">
          <FormField label="Name" htmlFor="cal-name">
            <Input id="cal-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoFocus required />
          </FormField>
          <FormField label="Type">
            <Select value={type} onValueChange={(v) => setType(v as CalendarType)}>
              <SelectTrigger className="w-full" aria-label="Calendar type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="personal">Personal</SelectItem>
                <SelectItem value="professional">Professional</SelectItem>
              </SelectContent>
            </Select>
          </FormField>
          <FormField label="Color">
            <ColorPicker value={color} onChange={setColor} />
          </FormField>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy || !name.trim()}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
