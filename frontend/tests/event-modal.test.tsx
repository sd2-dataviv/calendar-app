import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EventModal } from "@/components/events/event-modal";
import { keys } from "@/hooks/queries";
import type { Calendar, CalendarEvent } from "@/types";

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

vi.mock("@/hooks/use-event-ui", () => ({ useEventUi: () => ({ askScope: vi.fn() }) }));

const calendars: Calendar[] = [{ id: "c1", name: "Personal", color: "#10b981", type: "personal", is_default: true, access_role: "owner", owner: null, share_count: 0 }];

const json = (data: unknown) =>
  new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });

const clash = {
  id: "e1",
  occurrence_id: "e1",
  title: "Dentist",
  start_at: "2027-01-15T09:30:00Z",
  end_at: "2027-01-15T10:30:00Z",
  all_day: false,
  timezone: "UTC",
  status: "confirmed",
  calendar: calendars[0],
} as unknown as CalendarEvent;

const posts = (m: ReturnType<typeof vi.fn>) =>
  m.mock.calls.filter(([, init]) => (init as RequestInit | undefined)?.method === "POST");

function setup(conflicts: CalendarEvent[] = [], meetMind = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(keys.calendars, calendars);
  qc.setQueryData(keys.categories, []);
  qc.setQueryData(keys.meta, { email_enabled: false, assistant_enabled: false, platform_login: true, meet_mind_enabled: meetMind });
  const fetchMock = vi.fn(async (url: string) => (String(url).includes("/events/conflicts") ? json(conflicts) : json({})));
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
    expect(posts(fetchMock)).toHaveLength(0);
  });

  it("warns about overlapping events without blocking", async () => {
    const { fetchMock } = setup([clash]);
    expect(await screen.findByText("Overlaps with another event", {}, { timeout: 2000 })).toBeInTheDocument();
    expect(screen.getByText(/Dentist/)).toBeInTheDocument();
    const url = String(fetchMock.mock.calls.find(([u]) => String(u).includes("/events/conflicts"))![0]);
    expect(url).toContain("start=2027-01-15T09%3A00%3A00Z");
    expect(url).toContain("end=2027-01-15T10%3A00%3A00Z");
    await waitFor(() => expect(screen.getByRole("button", { name: "Create event" })).toBeEnabled());
  });

  it("starts as a one-off event", () => {
    setup();
    expect(screen.getByRole("combobox", { name: "Repeat" })).toHaveTextContent("Does not repeat");
  });

  it("offers a Meet Mind meeting only when it is connected", () => {
    setup();
    expect(screen.queryByLabelText("Meet Mind meeting")).not.toBeInTheDocument();
  });

  it("sends the meeting choice and an address that was typed but not added", async () => {
    const { user, fetchMock } = setup([], true);
    await user.type(screen.getByLabelText("Title"), "Kickoff");
    await user.click(screen.getByLabelText("Meet Mind meeting"));
    await user.type(screen.getByLabelText("Attendee email"), "bob@example.com");
    await user.click(screen.getByRole("button", { name: "Create event" }));
    await waitFor(() => expect(posts(fetchMock)).toHaveLength(1));
    const body = JSON.parse(String((posts(fetchMock)[0][1] as RequestInit).body));
    expect(body.video_meeting).toBe(true);
    expect(body.attendees).toEqual([expect.objectContaining({ email: "bob@example.com" })]);
  });

  it("adds and removes attendees", async () => {
    const { user } = setup();
    await user.type(screen.getByLabelText("Attendee email"), "bob@example.com{Enter}");
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove bob@example.com" }));
    expect(screen.queryByText("bob@example.com")).not.toBeInTheDocument();
  });
});
