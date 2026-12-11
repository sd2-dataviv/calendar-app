"use client";

import { CalendarDays, CheckCircle2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/hooks/use-auth";

const FEATURES = [
  "Day, week, month and year views",
  "Personal & professional calendars",
  "Reminders before every event",
  "Tasks with priorities and due dates",
];

export function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  const { status } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated") router.replace("/dashboard");
  }, [status, router]);

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-primary p-12 text-primary-foreground lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-2 text-lg font-semibold">
          <CalendarDays className="size-6" /> My Calendar
        </div>
        <div className="relative z-10 space-y-6">
          <h2 className="max-w-md text-4xl leading-tight font-semibold">Plan your work and life in one place.</h2>
          <ul className="space-y-3 text-primary-foreground/85">
            {FEATURES.map((f) => (
              <li key={f} className="flex items-center gap-2">
                <CheckCircle2 className="size-4" /> {f}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-primary-foreground/70">Personal & professional calendar management</p>
        <div className="absolute -right-24 -bottom-24 size-96 rounded-full bg-white/10" />
        <div className="absolute top-1/3 -right-10 size-40 rounded-full bg-white/10" />
      </div>
      <div className="flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm space-y-6">
          <div className="flex items-center gap-2 text-lg font-semibold text-primary lg:hidden">
            <CalendarDays className="size-6" /> My Calendar
          </div>
          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
            <p className="text-sm text-muted-foreground">{subtitle}</p>
          </div>
          {children}
        </div>
      </div>
    </div>
  );
}
