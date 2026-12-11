"use client";

import { Check, ChevronsUpDown } from "lucide-react";
import { DateTime } from "luxon";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { allTimeZones } from "@/lib/datetime";
import { cn } from "@/lib/utils";

function offsetLabel(zone: string) {
  return DateTime.now().setZone(zone).toFormat("'UTC'ZZ");
}

export function TimezoneSelect({ value, onChange, id }: { value: string; onChange: (tz: string) => void; id?: string }) {
  const [open, setOpen] = useState(false);
  const zones = useMemo(() => allTimeZones().map((z) => ({ zone: z, offset: offsetLabel(z) })), []);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button id={id} variant="outline" role="combobox" aria-expanded={open} className="w-full justify-between font-normal">
          <span className="truncate">
            {value.replace(/_/g, " ")} <span className="text-muted-foreground">({offsetLabel(value)})</span>
          </span>
          <ChevronsUpDown className="opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-(--radix-popover-trigger-width) p-0" align="start">
        <Command>
          <CommandInput placeholder="Search time zones…" />
          <CommandList className="max-h-72">
            <CommandEmpty>No time zone found.</CommandEmpty>
            <CommandGroup>
              {zones.map(({ zone, offset }) => (
                <CommandItem
                  key={zone}
                  value={`${zone} ${offset}`}
                  onSelect={() => {
                    onChange(zone);
                    setOpen(false);
                  }}
                >
                  <Check className={cn("size-4", value === zone ? "opacity-100" : "opacity-0")} />
                  <span className="flex-1 truncate">{zone.replace(/_/g, " ")}</span>
                  <span className="text-xs text-muted-foreground">{offset}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
