"use client";

import {
  Bell,
  BriefcaseBusiness,
  CalendarDays,
  CalendarRange,
  CheckSquare,
  EyeOff,
  Heart,
  LayoutDashboard,
  ListChecks,
  Plus,
  Search,
  Settings,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { MiniCalendar } from "@/components/calendar/mini-calendar";
import { CalendarDialog } from "@/components/settings/calendar-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Separator } from "@/components/ui/separator";
import { useCalendars, useDashboard } from "@/hooks/queries";
import { useEventUi } from "@/hooks/use-event-ui";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/dashboard/calendar", label: "Calendar", icon: CalendarDays },
  { href: "/dashboard/calendar?type=professional", label: "Professional", icon: BriefcaseBusiness },
  { href: "/dashboard/calendar?type=personal", label: "Personal", icon: Heart },
  { href: "/dashboard/events", label: "Events", icon: CalendarRange },
  { href: "/dashboard/tasks", label: "My Tasks", icon: ListChecks },
  { href: "/dashboard/search", label: "Search", icon: Search },
  { href: "/dashboard/notifications", label: "Notifications", icon: Bell },
  { href: "/dashboard/settings", label: "Settings", icon: Settings },
] as const;

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const params = useSearchParams();
  const type = params.get("type");
  const { data: summary } = useDashboard();
  const unread = summary?.unread_notifications ?? 0;

  const isActive = (href: string) => {
    const [path, query] = href.split("?");
    if (path !== pathname) return false;
    const hrefType = query ? new URLSearchParams(query).get("type") : null;
    return path === "/dashboard/calendar" ? hrefType === type : true;
  };

  return (
    <nav className="grid gap-0.5" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = isActive(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground",
              active && "bg-accent text-accent-foreground",
            )}
          >
            <Icon className="size-4" />
            <span className="flex-1">{label}</span>
            {label === "Notifications" && unread > 0 && (
              <Badge className="h-5 min-w-5 rounded-full px-1.5 text-[10px]">{unread > 99 ? "99+" : unread}</Badge>
            )}
          </Link>
        );
      })}
    </nav>
  );
}

function CalendarList() {
  const { data: calendars = [] } = useCalendars();
  const { hiddenCalendars, toggleCalendar } = useEventUi();
  const [open, setOpen] = useState(false);

  return (
    <div className="grid gap-1">
      <div className="flex items-center justify-between px-1">
        <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">My calendars</h3>
        <Button variant="ghost" size="icon-xs" aria-label="Add calendar" onClick={() => setOpen(true)}>
          <Plus />
        </Button>
      </div>
      <ul className="grid gap-0.5">
        {calendars.map((c) => {
          const hidden = hiddenCalendars.has(c.id);
          return (
            <li key={c.id} className="flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm">
              <Checkbox
                checked={!hidden}
                onCheckedChange={() => toggleCalendar(c.id)}
                aria-label={hidden ? `Show ${c.name} events` : `Hide ${c.name} events`}
                title={hidden ? "Hidden — click to show" : "Click to hide"}
                style={{ borderColor: c.color, backgroundColor: hidden ? undefined : c.color }}
                className="text-white data-[state=checked]:text-white"
              />
              <span className={cn("flex-1 truncate", hidden && "text-muted-foreground line-through decoration-1")}>
                {c.name}
              </span>
              {hidden ? (
                <EyeOff className="size-3.5 text-muted-foreground" aria-label="Hidden" />
              ) : (
                c.type === "professional" && <span className="text-[10px] text-muted-foreground">Work</span>
              )}
            </li>
          );
        })}
      </ul>
      <CalendarDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}

export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { openCreate } = useEventUi();
  return (
    <div className="flex h-full flex-col gap-5 overflow-y-auto p-4">
      <Link href="/dashboard" className="flex items-center gap-2 px-2 text-lg font-semibold" onClick={onNavigate}>
        <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
          <CheckSquare className="size-4" />
        </span>
        My Calendar
      </Link>
      <Button
        size="lg"
        className="w-full justify-start gap-2 shadow-sm"
        onClick={() => {
          openCreate();
          onNavigate?.();
        }}
      >
        <Plus /> Create event
      </Button>
      <Suspense>
        <NavLinks onNavigate={onNavigate} />
      </Suspense>
      <Separator />
      <Suspense>
        <MiniCalendar onNavigate={onNavigate} />
      </Suspense>
      <Separator />
      <CalendarList />
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="hidden w-72 shrink-0 border-r bg-sidebar lg:block">
      <div className="sticky top-0 h-screen">
        <SidebarContent />
      </div>
    </aside>
  );
}
