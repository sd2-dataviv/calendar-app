"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarDays, ListTodo, Search, SlidersHorizontal } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ColorDot } from "@/components/common/color-dot";
import { Button } from "@/components/ui/button";
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { keys } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { useEventUi } from "@/hooks/use-event-ui";
import { formatDateTime, formatEventWhen } from "@/lib/datetime";
import { dashboardService } from "@/services";

function useDebounced<T>(value: T, ms = 250) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function SearchCommand() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const q = useDebounced(query.trim());
  const { prefs } = useAuth();
  const { openDetails } = useEventUi();
  const router = useRouter();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const { data, isFetching } = useQuery({
    queryKey: keys.search(q),
    queryFn: ({ signal }) => dashboardService.search(q, signal),
    enabled: open && q.length > 0,
  });

  const close = () => {
    setOpen(false);
    setQuery("");
  };

  return (
    <>
      <Button
        variant="outline"
        onClick={() => setOpen(true)}
        className="h-9 w-full max-w-sm justify-start gap-2 text-muted-foreground sm:w-64"
        aria-label="Search events and tasks"
      >
        <Search />
        <span className="flex-1 text-left">Search…</span>
        <kbd className="hidden rounded border bg-muted px-1.5 font-mono text-[10px] sm:inline">Ctrl K</kbd>
      </Button>
      <CommandDialog
        open={open}
        onOpenChange={(o) => (o ? setOpen(true) : close())}
        title="Search"
        description="Find events and tasks"
      >
        <Command shouldFilter={false}>
          <CommandInput placeholder="Search events and tasks…" value={query} onValueChange={setQuery} />
          <CommandList>
            {q && !isFetching && data && !data.events.length && !data.tasks.length && (
              <CommandEmpty>No results for &ldquo;{q}&rdquo;</CommandEmpty>
            )}
            {!q && <p className="py-6 text-center text-sm text-muted-foreground">Type to search titles, locations and notes</p>}
            <CommandGroup>
              <CommandItem
                value="advanced-search"
                onSelect={() => {
                  close();
                  router.push(q ? `/dashboard/search?q=${encodeURIComponent(q)}` : "/dashboard/search");
                }}
              >
                {q ? <ArrowRight className="text-muted-foreground" /> : <SlidersHorizontal className="text-muted-foreground" />}
                <span className="flex-1">{q ? <>See all results for &ldquo;{q}&rdquo;</> : "Advanced search with filters"}</span>
              </CommandItem>
            </CommandGroup>
            {data && data.events.length > 0 && (
              <CommandGroup heading="Events">
                {data.events.map((e) => (
                  <CommandItem
                    key={e.occurrence_id || e.id}
                    value={`event-${e.occurrence_id || e.id}`}
                    onSelect={() => {
                      close();
                      openDetails(e);
                    }}
                  >
                    <CalendarDays className="text-muted-foreground" />
                    <ColorDot color={e.category?.color ?? e.calendar.color} />
                    <span className="flex-1 truncate">{e.title}</span>
                    <span className="text-xs text-muted-foreground">{formatEventWhen(e, prefs.timezone, prefs.time_format)}</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {data && data.tasks.length > 0 && (
              <CommandGroup heading="Tasks">
                {data.tasks.map((t) => (
                  <CommandItem
                    key={t.id}
                    value={`task-${t.id}`}
                    onSelect={() => {
                      close();
                      router.push(`/dashboard/tasks?highlight=${t.id}`);
                    }}
                  >
                    <ListTodo className="text-muted-foreground" />
                    <span className={t.status === "completed" ? "flex-1 truncate line-through" : "flex-1 truncate"}>{t.title}</span>
                    {t.due_at && (
                      <span className="text-xs text-muted-foreground">
                        {formatDateTime(t.due_at, prefs.timezone, prefs.time_format)}
                      </span>
                    )}
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
      </CommandDialog>
    </>
  );
}
