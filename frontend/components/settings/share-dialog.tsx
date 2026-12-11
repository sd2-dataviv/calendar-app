"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { keys, useShares } from "@/hooks/queries";
import { SHARE_ROLES } from "@/lib/access";
import { errorMessage } from "@/lib/api";
import { calendarService } from "@/services";
import type { Calendar, ShareRole } from "@/types";

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join("");
}

function RoleSelect({
  value,
  onChange,
  label,
  disabled,
}: {
  value: ShareRole;
  onChange: (r: ShareRole) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <Select value={value} onValueChange={(v) => onChange(v as ShareRole)} disabled={disabled}>
      <SelectTrigger size="sm" className="w-52" aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {SHARE_ROLES.map((r) => (
          <SelectItem key={r.value} value={r.value}>
            <span className="grid">
              <span>{r.label}</span>
              <span className="text-xs text-muted-foreground">{r.description}</span>
            </span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Owner's view: who a calendar is shared with, and with which rights. */
export function ShareDialog({
  calendar,
  onOpenChange,
}: {
  calendar: Calendar | null;
  onOpenChange: (open: boolean) => void;
}) {
  const qc = useQueryClient();
  const { data: shares, isLoading } = useShares(calendar?.id ?? null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<ShareRole>("view");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    if (!calendar) return;
    qc.invalidateQueries({ queryKey: keys.shares(calendar.id) });
    qc.invalidateQueries({ queryKey: keys.calendars });
  };

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!calendar || !email.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const share = await calendarService.share(calendar.id, email.trim(), role);
      toast.success(`Shared “${calendar.name}” with ${share.user.full_name}`);
      setEmail("");
      refresh();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={!!calendar}
      onOpenChange={(o) => {
        if (!o) {
          setError(null);
          setEmail("");
        }
        onOpenChange(o);
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Share “{calendar?.name}”</DialogTitle>
          <DialogDescription>
            Share with people who have a My Calendar account. They&apos;ll see it under “Shared with me”.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={add} className="grid gap-2">
          <Label htmlFor="share-email">Add people</Label>
          <div className="flex flex-wrap gap-2">
            <Input
              id="share-email"
              type="email"
              placeholder="name@example.com"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setError(null);
              }}
              className="min-w-48 flex-1"
              autoComplete="off"
            />
            <RoleSelect value={role} onChange={setRole} label="Permission for new person" />
            <Button type="submit" disabled={busy || !email.trim()}>
              <UserPlus /> Share
            </Button>
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
        </form>

        <div className="grid gap-2">
          <h3 className="text-sm font-medium">People with access</h3>
          {isLoading && <Skeleton className="h-12 w-full" />}
          {shares && shares.length === 0 && (
            <p className="text-sm text-muted-foreground">Only you can see this calendar.</p>
          )}
          <ul className="grid gap-2">
            {shares?.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-2">
                <Avatar className="size-8">
                  <AvatarFallback className="text-xs">{initials(s.user.full_name)}</AvatarFallback>
                </Avatar>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{s.user.full_name}</p>
                  <p className="truncate text-xs text-muted-foreground">{s.user.email}</p>
                </div>
                <RoleSelect
                  value={s.role}
                  label={`Permission for ${s.user.email}`}
                  onChange={async (r) => {
                    try {
                      await calendarService.updateShare(calendar!.id, s.id, r);
                      refresh();
                    } catch (err) {
                      toast.error(errorMessage(err));
                    }
                  }}
                />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Stop sharing with ${s.user.email}`}
                  onClick={async () => {
                    try {
                      await calendarService.removeShare(calendar!.id, s.id);
                      toast.success(`${s.user.full_name} no longer has access`);
                      refresh();
                    } catch (err) {
                      toast.error(errorMessage(err));
                    }
                  }}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        </div>
      </DialogContent>
    </Dialog>
  );
}
