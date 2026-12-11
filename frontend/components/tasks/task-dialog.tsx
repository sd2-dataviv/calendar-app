"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { ColorDot } from "@/components/common/color-dot";
import { FormField } from "@/components/common/form-field";
import { initialTaskValues, taskFormSchema, taskFormToPayload, type TaskFormValues } from "@/components/tasks/task-form";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useCalendars, useSaveTask } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { errorMessage } from "@/lib/api";
import type { Task } from "@/types";

const NONE = "__none__";

export function TaskDialog({ open, onOpenChange, task }: { open: boolean; onOpenChange: (o: boolean) => void; task?: Task | null }) {
  const { prefs } = useAuth();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{task ? "Edit task" : "New task"}</DialogTitle>
        </DialogHeader>
        {open && (
          <TaskForm
            key={task?.id ?? "new"}
            taskId={task?.id}
            initial={initialTaskValues(task, prefs.timezone)}
            tz={prefs.timezone}
            onDone={() => onOpenChange(false)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function TaskForm({ initial, taskId, tz, onDone }: { initial: TaskFormValues; taskId?: string; tz: string; onDone: () => void }) {
  const { data: calendars = [] } = useCalendars();
  const save = useSaveTask();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<TaskFormValues>({ resolver: zodResolver(taskFormSchema), defaultValues: initial });
  const { register, control, formState } = form;

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      await save.mutateAsync({ id: taskId, data: taskFormToPayload(values, tz) });
      onDone();
    } catch (e) {
      setError(errorMessage(e, "Could not save task"));
    }
  });

  return (
    <form onSubmit={onSubmit} className="grid gap-4" noValidate>
      <FormField label="Title" htmlFor="task-title" error={formState.errors.title?.message}>
        <Input id="task-title" autoFocus placeholder="What needs to be done?" {...register("title")} />
      </FormField>
      <FormField label="Description" htmlFor="task-desc">
        <Textarea id="task-desc" rows={3} {...register("description")} />
      </FormField>
      <FormField label="Due" htmlFor="task-due" error={formState.errors.dueDate?.message} hint="Leave the time empty for end of day">
        <div className="flex gap-2">
          <Input id="task-due" type="date" {...register("dueDate")} />
          <Input aria-label="Due time" type="time" className="w-36" {...register("dueTime")} />
        </div>
      </FormField>
      <div className="grid gap-3 sm:grid-cols-3">
        <FormField label="Priority">
          <Controller
            control={control}
            name="priority"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange}>
                <SelectTrigger className="w-full" aria-label="Priority">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="low">Low</SelectItem>
                  <SelectItem value="medium">Medium</SelectItem>
                  <SelectItem value="high">High</SelectItem>
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
        <FormField label="Status">
          <Controller
            control={control}
            name="status"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange}>
                <SelectTrigger className="w-full" aria-label="Status">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="pending">Pending</SelectItem>
                  <SelectItem value="in_progress">In progress</SelectItem>
                  <SelectItem value="completed">Completed</SelectItem>
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
        <FormField label="Calendar">
          <Controller
            control={control}
            name="calendarId"
            render={({ field }) => (
              <Select value={field.value || NONE} onValueChange={(v) => field.onChange(v === NONE ? "" : v)}>
                <SelectTrigger className="w-full" aria-label="Calendar">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>None</SelectItem>
                  {calendars.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      <ColorDot color={c.color} /> {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </FormField>
      </div>
      {error && (
        <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" disabled={formState.isSubmitting}>
          {formState.isSubmitting ? "Saving…" : taskId ? "Save changes" : "Create task"}
        </Button>
      </DialogFooter>
    </form>
  );
}
