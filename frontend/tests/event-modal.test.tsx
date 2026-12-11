import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EventModal } from "@/components/events/event-modal";
import { keys } from "@/hooks/queries";
import type { Calendar } from "@/types";

vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({
    prefs: {
      timezone: "UTC",
      week_start: 0,
      default_view: "week",
      time_format: "24h",
      default_reminder_minutes: 10,
      theme: "light",
    },
  }),
}));

const calendars: Calendar[] = [{ id: "c1", name: "Personal", color: "#10b981", type: "personal", is_default: true }];

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(keys.calendars, calendars);
  qc.setQueryData(keys.categories, []);
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={qc}>
      <EventModal open onOpenChange={() => {}} defaults={{ start: "2027-01-15T09:00:00Z", end: "2027-01-15T10:00:00Z" }} />
    </QueryClientProvider>,
  );
  return { fetchMock, user: userEvent.setup() };
}

describe("EventModal", () => {
  it("prefills the selected slot and the default reminder", () => {
    setup();
    expect(screen.getByLabelText("Starts")).toHaveValue("2027-01-15");
    expect(screen.getByLabelText("Start time")).toHaveValue("09:00");
    expect(screen.getByLabelText("End time")).toHaveValue("10:00");
    expect(screen.getByRole("button", { name: "10 min" })).toHaveAttribute("aria-pressed", "true");
  });

  it("blocks submission without a title or with an end before the start", async () => {
    const { user, fetchMock } = setup();
    await user.click(screen.getByRole("button", { name: "Create event" }));
    expect(await screen.findByText("Title is required")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Title"), "Planning");
    const endTime = screen.getByLabelText("End time");
    await user.clear(endTime);
    await user.type(endTime, "08:00");
    await user.click(screen.getByRole("button", { name: "Create event" }));
    expect(await screen.findByText("End must be after start")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("adds and removes attendees", async () => {
    const { user } = setup();
    await user.type(screen.getByLabelText("Attendee email"), "bob@example.com{Enter}");
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove bob@example.com" }));
    expect(screen.queryByText("bob@example.com")).not.toBeInTheDocument();
  });
});
