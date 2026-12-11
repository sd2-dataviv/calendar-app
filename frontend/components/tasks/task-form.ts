import { z } from "zod";

import { localToUtcIso, utcToLocalParts } from "@/lib/datetime";
import type { Task, TaskPayload } from "@/types";

export const taskFormSchema = z
  .object({
    title: z.string().trim().min(1, "Title is required").max(200, "Title is too long"),
    description: z.string().max(10000),
    dueDate: z.string(),
    dueTime: z.string(),
    priority: z.enum(["low", "medium", "high"]),
    status: z.enum(["pending", "in_progress", "completed"]),
    calendarId: z.string(),
  })
  .superRefine((v, ctx) => {
    if (v.dueTime && !v.dueDate) ctx.addIssue({ code: "custom", path: ["dueDate"], message: "Pick a date for the due time" });
  });

export type TaskFormValues = z.infer<typeof taskFormSchema>;

export function initialTaskValues(task: Task | null | undefined, tz: string): TaskFormValues {
  if (!task) {
    return { title: "", description: "", dueDate: "", dueTime: "", priority: "medium", status: "pending", calendarId: "" };
  }
  const due = task.due_at ? utcToLocalParts(task.due_at, tz) : null;
  return {
    title: task.title,
    description: task.description ?? "",
    dueDate: due?.date ?? "",
    dueTime: due?.time ?? "",
    priority: task.priority,
    status: task.status,
    calendarId: task.calendar_id ?? "",
  };
}

/** A due date without a time means "end of that day" in the user's time zone. */
export function taskFormToPayload(v: TaskFormValues, tz: string): TaskPayload {
  return {
    title: v.title.trim(),
    description: v.description.trim() || null,
    due_at: v.dueDate ? localToUtcIso(v.dueDate, v.dueTime || "23:59", tz) : null,
    priority: v.priority,
    status: v.status,
    calendar_id: v.calendarId || null,
  };
}
