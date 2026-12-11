"use client";

import { CalendarClock, MoreHorizontal, Pencil, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useDeleteTask, usePatchTask } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { formatDateTime, isOverdue } from "@/lib/datetime";
import { cn } from "@/lib/utils";
import type { Task, TaskPriority, TaskStatus } from "@/types";

export const PRIORITY_STYLES: Record<TaskPriority, string> = {
  high: "bg-red-500/10 text-red-600 dark:text-red-400",
  medium: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
  low: "bg-slate-500/10 text-slate-600 dark:text-slate-300",
};

export const STATUS_LABELS: Record<TaskStatus, string> = {
  pending: "Pending",
  in_progress: "In progress",
  completed: "Completed",
};

export function TaskItem({
  task,
  onEdit,
  compact = false,
  highlighted = false,
}: {
  task: Task;
  onEdit?: (t: Task) => void;
  compact?: boolean;
  highlighted?: boolean;
}) {
  const { prefs } = useAuth();
  const patch = usePatchTask();
  const del = useDeleteTask();
  const done = task.status === "completed";
  const overdue = !done && isOverdue(task.due_at);

  return (
    <div
      id={`task-${task.id}`}
      className={cn(
        "group flex items-start gap-3 rounded-lg p-2.5 transition-colors hover:bg-muted/60",
        highlighted && "bg-accent ring-2 ring-primary/40",
      )}
    >
      <Checkbox
        className="mt-0.5"
        checked={done}
        aria-label={done ? `Mark "${task.title}" as not done` : `Mark "${task.title}" as done`}
        onCheckedChange={(c) => patch.mutate({ id: task.id, data: { status: c ? "completed" : "pending" } })}
      />
      <div className="min-w-0 flex-1">
        <p className={cn("text-sm font-medium", done && "text-muted-foreground line-through")}>{task.title}</p>
        {!compact && task.description && <p className="line-clamp-2 text-xs text-muted-foreground">{task.description}</p>}
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <Badge variant="secondary" className={cn("h-5 px-1.5 text-[10px] capitalize", PRIORITY_STYLES[task.priority])}>
            {task.priority}
          </Badge>
          {!compact && task.status === "in_progress" && (
            <Badge variant="outline" className="h-5 px-1.5 text-[10px]">
              In progress
            </Badge>
          )}
          {task.due_at && (
            <span className={cn("flex items-center gap-1 text-[11px] text-muted-foreground", overdue && "font-medium text-destructive")}>
              <CalendarClock className="size-3" />
              {overdue && "Overdue · "}
              {formatDateTime(task.due_at, prefs.timezone, prefs.time_format)}
            </span>
          )}
        </div>
      </div>
      {onEdit && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${task.title}`} className="opacity-60 group-hover:opacity-100">
              <MoreHorizontal />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-44">
            <DropdownMenuItem onSelect={() => onEdit(task)}>
              <Pencil /> Edit
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuLabel className="text-xs text-muted-foreground">Status</DropdownMenuLabel>
            <DropdownMenuRadioGroup
              value={task.status}
              onValueChange={(s) => patch.mutate({ id: task.id, data: { status: s as TaskStatus } })}
            >
              {(Object.keys(STATUS_LABELS) as TaskStatus[]).map((s) => (
                <DropdownMenuRadioItem key={s} value={s}>
                  {STATUS_LABELS[s]}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem variant="destructive" onSelect={() => del.mutate(task.id)}>
              <Trash2 /> Delete
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}

export function TaskList({
  tasks,
  onEdit,
  compact,
  highlightId,
}: {
  tasks: Task[];
  onEdit?: (t: Task) => void;
  compact?: boolean;
  highlightId?: string | null;
}) {
  return (
    <div className="grid gap-0.5">
      {tasks.map((t) => (
        <TaskItem key={t.id} task={t} onEdit={onEdit} compact={compact} highlighted={t.id === highlightId} />
      ))}
    </div>
  );
}
