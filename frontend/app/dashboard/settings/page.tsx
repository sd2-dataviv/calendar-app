"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Download, LogOut, Mail, Plus, Trash2, Upload, Users } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { FormField } from "@/components/common/form-field";
import { CalendarDialog, ColorPicker, PALETTE } from "@/components/settings/calendar-dialog";
import { NotificationPreferencesCard, WorkingHoursCard } from "@/components/settings/preference-cards";
import { ShareDialog } from "@/components/settings/share-dialog";
import { TimezoneSelect } from "@/components/settings/timezone-select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { keys, useCalendars, useCategories, useMeta } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { browserNotificationsSupported, requestBrowserNotifications } from "@/hooks/use-notifications";
import { ownCalendars, ROLE_LABEL, sharedCalendars } from "@/lib/access";
import { errorMessage } from "@/lib/api";
import { reminderLabel, REMINDER_OPTIONS } from "@/lib/datetime";
import { calendarService, categoryService, userService } from "@/services";
import type {
  Calendar,
  CalendarType,
  CalendarViewName,
  Category,
  ImportResult,
  Preferences,
  ThemePref,
  TimeFormat,
} from "@/types";

const NO_REMINDER = "none";

function ProfileCard() {
  const { user, setUser } = useAuth();
  const [name, setName] = useState(user?.full_name ?? "");
  const [busy, setBusy] = useState(false);
  if (!user) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Profile</CardTitle>
        <CardDescription>Your personal information.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              setUser(await userService.update({ full_name: name.trim() }));
              toast.success("Profile updated");
            } catch (err) {
              toast.error(errorMessage(err));
            } finally {
              setBusy(false);
            }
          }}
        >
          <FormField label="Full name" htmlFor="full_name">
            <Input id="full_name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required />
          </FormField>
          <FormField label="Email" htmlFor="email">
            <Input id="email" value={user.email} disabled />
          </FormField>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={busy || !name.trim() || name.trim() === user.full_name}>
              Save profile
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function PreferencesCard() {
  const { prefs, setPrefs } = useAuth();
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Preferences>(prefs);
  const [busy, setBusy] = useState(false);
  // Only the fields shown here: the other cards save their own preferences.
  const pick = (p: Preferences) => ({
    timezone: p.timezone,
    week_start: p.week_start,
    default_view: p.default_view,
    time_format: p.time_format,
    default_reminder_minutes: p.default_reminder_minutes,
    theme: p.theme,
  });
  const draftRest = pick(draft);
  const prefsRest = pick(prefs);
  const dirty = JSON.stringify(draftRest) !== JSON.stringify(prefsRest);
  const set = <K extends keyof Preferences>(k: K, v: Preferences[K]) => setDraft((d) => ({ ...d, [k]: v }));

  return (
    <Card>
      <CardHeader>
        <CardTitle>Preferences</CardTitle>
        <CardDescription>Time zone and how your calendar is displayed.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2">
        <FormField label="Time zone" htmlFor="tz" className="sm:col-span-2">
          <TimezoneSelect id="tz" value={draft.timezone} onChange={(tz) => set("timezone", tz)} />
        </FormField>
        <FormField label="Week starts on">
          <Select value={String(draft.week_start)} onValueChange={(v) => set("week_start", Number(v))}>
            <SelectTrigger className="w-full" aria-label="Week starts on">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="0">Sunday</SelectItem>
              <SelectItem value="1">Monday</SelectItem>
            </SelectContent>
          </Select>
        </FormField>
        <FormField label="Default calendar view">
          <Select value={draft.default_view} onValueChange={(v) => set("default_view", v as CalendarViewName)}>
            <SelectTrigger className="w-full" aria-label="Default calendar view">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="day">Day</SelectItem>
              <SelectItem value="week">Week</SelectItem>
              <SelectItem value="month">Month</SelectItem>
              <SelectItem value="year">Year</SelectItem>
            </SelectContent>
          </Select>
        </FormField>
        <FormField label="Time format">
          <Select value={draft.time_format} onValueChange={(v) => set("time_format", v as TimeFormat)}>
            <SelectTrigger className="w-full" aria-label="Time format">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="12h">12-hour (2:30 PM)</SelectItem>
              <SelectItem value="24h">24-hour (14:30)</SelectItem>
            </SelectContent>
          </Select>
        </FormField>
        <FormField label="Default event reminder">
          <Select
            value={draft.default_reminder_minutes === null ? NO_REMINDER : String(draft.default_reminder_minutes)}
            onValueChange={(v) => set("default_reminder_minutes", v === NO_REMINDER ? null : Number(v))}
          >
            <SelectTrigger className="w-full" aria-label="Default event reminder">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NO_REMINDER}>No reminder</SelectItem>
              {REMINDER_OPTIONS.map((o) => (
                <SelectItem key={o.value} value={String(o.value)}>
                  {reminderLabel(o.value)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </FormField>
        <FormField label="Theme" className="sm:col-span-2">
          <Select value={draft.theme} onValueChange={(v) => set("theme", v as ThemePref)}>
            <SelectTrigger className="w-full sm:w-1/2" aria-label="Theme">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="system">System</SelectItem>
              <SelectItem value="light">Light</SelectItem>
              <SelectItem value="dark">Dark</SelectItem>
            </SelectContent>
          </Select>
        </FormField>
        <div className="flex gap-2 sm:col-span-2">
          <Button
            disabled={!dirty || busy}
            onClick={async () => {
              setBusy(true);
              try {
                const saved = await userService.updatePreferences(draftRest);
                const tzChanged = saved.timezone !== prefs.timezone;
                setPrefs(saved);
                setDraft(saved);
                if (tzChanged) qc.invalidateQueries();
                toast.success("Preferences saved");
              } catch (err) {
                toast.error(errorMessage(err));
              } finally {
                setBusy(false);
              }
            }}
          >
            Save preferences
          </Button>
          {dirty && (
            <Button variant="ghost" onClick={() => setDraft(prefs)}>
              Reset
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function BrowserNotificationsCard() {
  const [permission, setPermission] = useState<string>(() =>
    browserNotificationsSupported() ? Notification.permission : "unsupported",
  );
  const label: Record<string, string> = {
    granted: "Enabled",
    denied: "Blocked in browser settings",
    default: "Not enabled",
    unsupported: "Not supported in this browser",
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Browser notifications</CardTitle>
        <CardDescription>Show desktop alerts when a reminder fires while the app is open.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-center gap-3">
        <Badge variant={permission === "granted" ? "default" : "secondary"}>{label[permission] ?? permission}</Badge>
        {permission === "default" && (
          <Button size="sm" onClick={async () => setPermission(await requestBrowserNotifications())}>
            Enable notifications
          </Button>
        )}
        {permission === "granted" && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => new Notification("My Calendar", { body: "Notifications are working 🎉" })}
          >
            Send test
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

function EmailNotificationsCard() {
  const { prefs, setPrefs } = useAuth();
  const { data: meta } = useMeta();
  const [busy, setBusy] = useState(false);
  const available = meta?.email_enabled ?? false;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Mail className="size-4" /> E-mail notifications
        </CardTitle>
        <CardDescription>Also send event reminders and task due alerts to your e-mail address.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2">
        <div className="flex items-center gap-3">
          <Switch
            id="email-notifications"
            checked={prefs.email_notifications}
            disabled={busy || (!available && !prefs.email_notifications)}
            onCheckedChange={async (on) => {
              setBusy(true);
              try {
                setPrefs(await userService.updatePreferences({ email_notifications: on }));
                toast.success(on ? "E-mail notifications on" : "E-mail notifications off");
              } catch (err) {
                toast.error(errorMessage(err));
              } finally {
                setBusy(false);
              }
            }}
          />
          <Label htmlFor="email-notifications">Send reminders by e-mail</Label>
        </div>
        {meta && !available && (
          <p className="text-xs text-muted-foreground">
            E-mail isn&apos;t configured on this server (set SMTP_HOST), so only in-app and browser notifications are sent.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const ALL_CALENDARS = "__all__";

function ImportExportCard() {
  const { data: allCalendars = [] } = useCalendars();
  // Shared calendars can be exported if you can see their details; imports go to your own.
  const calendars = ownCalendars(allCalendars);
  const exportable = allCalendars.filter((c) => c.access_role !== "free_busy");
  const qc = useQueryClient();
  const [exportId, setExportId] = useState(ALL_CALENDARS);
  const [importId, setImportId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<"export" | "import" | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const targetId = importId || calendars.find((c) => c.is_default)?.id || "";

  const doExport = async () => {
    setBusy("export");
    try {
      const cal = exportable.find((c) => c.id === exportId);
      const blob = await calendarService.exportIcs(cal?.id);
      const name = (cal?.name ?? "My Calendar").replace(/[^\w\- ]+/g, "_").trim() || "calendar";
      downloadBlob(blob, `${name}.ics`);
    } catch (err) {
      toast.error(errorMessage(err, "Export failed"));
    } finally {
      setBusy(null);
    }
  };

  const doImport = async () => {
    if (!file || !targetId) return;
    setBusy("import");
    setResult(null);
    try {
      const r = await calendarService.importIcs(targetId, file);
      setResult(r);
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: keys.dashboard });
      toast.success(`Imported ${r.created + r.updated} event${r.created + r.updated === 1 ? "" : "s"}`);
      setFile(null);
      if (fileRef.current) fileRef.current.value = "";
    } catch (err) {
      toast.error(errorMessage(err, "Import failed"));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Import &amp; export</CardTitle>
        <CardDescription>
          iCalendar (.ics) files work with Google Calendar, Outlook and Apple Calendar. Re-importing a file updates the
          events it created instead of duplicating them.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5">
        <div className="grid gap-2">
          <Label>Export</Label>
          <div className="flex flex-wrap gap-2">
            <Select value={exportId} onValueChange={setExportId}>
              <SelectTrigger className="w-56" aria-label="Calendar to export">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_CALENDARS}>All my calendars</SelectItem>
                {exportable.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" onClick={doExport} disabled={busy !== null}>
              <Download /> {busy === "export" ? "Exporting…" : "Download .ics"}
            </Button>
          </div>
        </div>
        <div className="grid gap-2">
          <Label htmlFor="ics-file">Import</Label>
          <div className="flex flex-wrap gap-2">
            <Input
              ref={fileRef}
              id="ics-file"
              type="file"
              accept=".ics,text/calendar"
              className="w-64"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setResult(null);
              }}
            />
            <Select value={targetId} onValueChange={setImportId}>
              <SelectTrigger className="w-44" aria-label="Import into calendar">
                <SelectValue placeholder="Calendar" />
              </SelectTrigger>
              <SelectContent>
                {calendars.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button onClick={doImport} disabled={!file || !targetId || busy !== null}>
              <Upload /> {busy === "import" ? "Importing…" : "Import"}
            </Button>
          </div>
          {result && (
            <div role="status" className="rounded-md bg-muted/60 p-3 text-sm">
              <p>
                {result.created} created · {result.updated} updated · {result.skipped} skipped
              </p>
              {result.errors.length > 0 && (
                <ul className="mt-1 max-h-32 list-disc overflow-y-auto pl-5 text-xs text-muted-foreground">
                  {result.errors.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function CalendarRow({ cal, onShare }: { cal: Calendar; onShare: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(cal.name);
  const update = async (data: Partial<Pick<Calendar, "name" | "color" | "type">>) => {
    try {
      await calendarService.update(cal.id, data);
      qc.invalidateQueries({ queryKey: keys.calendars });
      qc.invalidateQueries({ queryKey: ["events"] });
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <li className="grid gap-2 rounded-lg border p-3 sm:grid-cols-[1fr_auto_auto] sm:items-center">
      <div className="flex items-center gap-2">
        <Input
          aria-label="Calendar name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name.trim() && name.trim() !== cal.name && update({ name: name.trim() })}
          className="h-8"
        />
        {cal.is_default && <Badge variant="secondary">Default</Badge>}
      </div>
      <Select value={cal.type} onValueChange={(v) => update({ type: v as CalendarType })}>
        <SelectTrigger size="sm" className="w-36" aria-label="Calendar type">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="personal">Personal</SelectItem>
          <SelectItem value="professional">Professional</SelectItem>
        </SelectContent>
      </Select>
      <div className="flex items-center gap-2">
        <ColorPicker value={cal.color} onChange={(c) => update({ color: c })} />
        <Button variant="outline" size="sm" onClick={onShare} aria-label={`Share ${cal.name}`}>
          <Users /> {cal.share_count > 0 ? cal.share_count : "Share"}
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={`Delete ${cal.name}`}
          disabled={cal.is_default}
          onClick={async () => {
            if (!confirm(`Delete "${cal.name}" and all of its events?`)) return;
            try {
              await calendarService.remove(cal.id);
              qc.invalidateQueries();
              toast.success("Calendar deleted");
            } catch (e) {
              toast.error(errorMessage(e));
            }
          }}
        >
          <Trash2 />
        </Button>
      </div>
    </li>
  );
}

function CalendarsCard() {
  const { data: allCalendars = [] } = useCalendars();
  const calendars = ownCalendars(allCalendars);
  const [open, setOpen] = useState(false);
  const [sharing, setSharing] = useState<Calendar | null>(null);
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-2">
        <div className="grid gap-1.5">
          <CardTitle>Calendars</CardTitle>
          <CardDescription>Professional calendars appear under “Professional”; personal ones under “Personal”.</CardDescription>
        </div>
        <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
          <Plus /> Add
        </Button>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-2">
          {calendars.map((c) => (
            <CalendarRow key={`${c.id}-${c.name}`} cal={c} onShare={() => setSharing(c)} />
          ))}
        </ul>
        <CalendarDialog open={open} onOpenChange={setOpen} />
        <ShareDialog
          calendar={sharing && (calendars.find((c) => c.id === sharing.id) ?? sharing)}
          onOpenChange={(o) => !o && setSharing(null)}
        />
      </CardContent>
    </Card>
  );
}

function SharedWithMeCard() {
  const qc = useQueryClient();
  const { data: calendars = [] } = useCalendars();
  const shared = sharedCalendars(calendars);
  if (!shared.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Shared with me</CardTitle>
        <CardDescription>Calendars other people shared with you. Only the owner can change your access.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="grid gap-2">
          {shared.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-3 rounded-lg border p-3">
              <span className="size-3 rounded-full" style={{ backgroundColor: c.color }} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{c.name}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {c.owner?.full_name} ({c.owner?.email})
                </p>
              </div>
              <Badge variant="secondary">{ROLE_LABEL[c.access_role]}</Badge>
              <Button
                variant="ghost"
                size="sm"
                onClick={async () => {
                  if (!confirm(`Remove “${c.name}” from your calendars? ${c.owner?.full_name} can share it again.`)) return;
                  try {
                    await calendarService.leave(c.id);
                    qc.invalidateQueries({ queryKey: keys.calendars });
                    qc.invalidateQueries({ queryKey: ["events"] });
                    qc.invalidateQueries({ queryKey: keys.dashboard });
                    toast.success(`Removed “${c.name}”`);
                  } catch (e) {
                    toast.error(errorMessage(e));
                  }
                }}
              >
                <LogOut /> Remove
              </Button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function CategoryRow({ cat }: { cat: Category }) {
  const qc = useQueryClient();
  const [name, setName] = useState(cat.name);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: keys.categories });
    qc.invalidateQueries({ queryKey: ["events"] });
    qc.invalidateQueries({ queryKey: keys.dashboard });
  };
  const update = async (data: Partial<Pick<Category, "name" | "color">>) => {
    try {
      await categoryService.update(cat.id, data);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-lg border p-3">
      <Input
        aria-label="Category name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        onBlur={() => name.trim() && name.trim() !== cat.name && update({ name: name.trim() })}
        className="h-8 max-w-56 flex-1"
      />
      <ColorPicker value={cat.color} onChange={(c) => update({ color: c })} />
      <Button
        variant="ghost"
        size="icon-sm"
        className="ml-auto"
        aria-label={`Delete ${cat.name}`}
        onClick={async () => {
          try {
            await categoryService.remove(cat.id);
            refresh();
            toast.success("Category deleted");
          } catch (e) {
            toast.error(errorMessage(e));
          }
        }}
      >
        <Trash2 />
      </Button>
    </li>
  );
}

function CategoriesCard() {
  const qc = useQueryClient();
  const { data: categories = [] } = useCategories();
  const [name, setName] = useState("");
  return (
    <Card>
      <CardHeader>
        <CardTitle>Categories</CardTitle>
        <CardDescription>Event types and their colors (e.g. Meeting, Holiday).</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <ul className="grid gap-2">
          {categories.map((c) => (
            <CategoryRow key={`${c.id}-${c.name}`} cat={c} />
          ))}
        </ul>
        <form
          className="flex gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!name.trim()) return;
            try {
              await categoryService.create({ name: name.trim(), color: PALETTE[categories.length % PALETTE.length] });
              setName("");
              qc.invalidateQueries({ queryKey: keys.categories });
            } catch (err) {
              toast.error(errorMessage(err));
            }
          }}
        >
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="New category name" maxLength={60} aria-label="New category name" />
          <Button type="submit" variant="outline" disabled={!name.trim()}>
            <Plus /> Add
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function PasswordCard() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const tooShort = next.length > 0 && next.length < 8;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Password</CardTitle>
        <CardDescription>Changing your password signs out your other sessions.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4 sm:grid-cols-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            try {
              await userService.changePassword(current, next);
              setCurrent("");
              setNext("");
              toast.success("Password changed");
            } catch (err) {
              toast.error(errorMessage(err));
            } finally {
              setBusy(false);
            }
          }}
        >
          <FormField label="Current password" htmlFor="cur-pw">
            <Input id="cur-pw" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
          </FormField>
          <FormField label="New password" htmlFor="new-pw" error={tooShort ? "Use at least 8 characters" : undefined}>
            <Input id="new-pw" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
          </FormField>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={busy || !current || next.length < 8}>
              Change password
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

export default function SettingsPage() {
  const { data: meta } = useMeta();
  return (
    <div className="mx-auto grid max-w-3xl gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
      <ProfileCard />
      <PreferencesCard />
      <WorkingHoursCard />
      <BrowserNotificationsCard />
      <EmailNotificationsCard />
      <NotificationPreferencesCard />
      <CalendarsCard />
      <SharedWithMeCard />
      <ImportExportCard />
      <CategoriesCard />
      {meta && !meta.platform_login && <PasswordCard />}
    </div>
  );
}
