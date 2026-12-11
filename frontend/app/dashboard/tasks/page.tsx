"use client";

import { ListTodo, Plus } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { TaskDialog } from "@/components/tasks/task-dialog";
import { TaskList } from "@/components/tasks/task-list";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useTasks } from "@/hooks/queries";
import type { Task, TaskPriority, TaskStatus } from "@/types";

const PAGE_SIZE = 20;
const TABS: { value: string; label: string; status?: TaskStatus[] }[] = [
  { value: "open", label: "Open", status: ["pending", "in_progress"] },
  { value: "in_progress", label: "In progress", status: ["in_progress"] },
  { value: "completed", label: "Completed", status: ["completed"] },
  { value: "all", label: "All" },
];

function TasksContent() {
  const params = useSearchParams();
  const highlight = params.get("highlight");
  const [tab, setTab] = useState(highlight ? "all" : "open");
  const [priority, setPriority] = useState<TaskPriority | "all">("all");
  const [page, setPage] = useState(0);
  const [dialog, setDialog] = useState<{ open: boolean; task?: Task | null }>({ open: false });

  const query = useMemo(
    () => ({
      status: TABS.find((t) => t.value === tab)?.status,
      priority: priority === "all" ? undefined : priority,
      limit: highlight ? 200 : PAGE_SIZE,
      offset: highlight ? 0 : page * PAGE_SIZE,
    }),
    [tab, priority, page, highlight],
  );
  const { data, isLoading } = useTasks(query);
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  useEffect(() => {
    if (highlight && data) document.getElementById(`task-${highlight}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight, data]);

  return (
    <div className="mx-auto grid max-w-3xl gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">My Tasks</h1>
        <Button onClick={() => setDialog({ open: true, task: null })}>
          <Plus /> New task
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs
          value={tab}
          onValueChange={(v) => {
            setTab(v);
            setPage(0);
          }}
        >
          <TabsList>
            {TABS.map((t) => (
              <TabsTrigger key={t.value} value={t.value}>
                {t.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <Select
          value={priority}
          onValueChange={(v) => {
            setPriority(v as TaskPriority | "all");
            setPage(0);
          }}
        >
          <SelectTrigger className="w-40" size="sm" aria-label="Priority filter">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All priorities</SelectItem>
            <SelectItem value="high">High</SelectItem>
            <SelectItem value="medium">Medium</SelectItem>
            <SelectItem value="low">Low</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <Card>
        <CardContent>
          {isLoading ? (
            <div className="grid gap-2">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : data?.items.length ? (
            <TaskList tasks={data.items} onEdit={(task) => setDialog({ open: true, task })} highlightId={highlight} />
          ) : (
            <EmptyState
              icon={ListTodo}
              title={tab === "completed" ? "No completed tasks yet" : "No tasks here"}
              action={
                <Button size="sm" variant="outline" onClick={() => setDialog({ open: true, task: null })}>
                  <Plus /> Add a task
                </Button>
              }
            />
          )}
        </CardContent>
      </Card>

      {!highlight && total > PAGE_SIZE && (
        <div className="flex items-center justify-between text-sm text-muted-foreground">
          <span>
            {page * PAGE_SIZE + 1}–{Math.min(total, (page + 1) * PAGE_SIZE)} of {total}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
              Previous
            </Button>
            <Button variant="outline" size="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>
              Next
            </Button>
          </div>
        </div>
      )}

      <TaskDialog open={dialog.open} task={dialog.task} onOpenChange={(open) => setDialog((d) => ({ ...d, open }))} />
    </div>
  );
}

export default function TasksPage() {
  return (
    <Suspense fallback={<Skeleton className="mx-auto h-64 max-w-3xl" />}>
      <TasksContent />
    </Suspense>
  );
}
