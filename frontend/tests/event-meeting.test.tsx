import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MeetingSection, ResponseButtons } from "@/components/events/event-meeting";
import { invitationText, isLongerThanMeeting } from "@/lib/meeting";
import type { CalendarEvent } from "@/types";

vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ prefs: { timezone: "UTC", time_format: "24h" } }) }));

const meeting = { join_url: "https://meet.test/m/abc-defg-hij", join_code: "abc-defg-hij", time_limit_minutes: 60 };
const event = {
  id: "e1",
  occurrence_id: "e1",
  recurring_event_id: null,
  original_start_at: null,
  is_recurring: false,
  title: "Kickoff",
  location: null,
  start_at: "2099-01-15T09:00:00Z",
  end_at: "2099-01-15T10:00:00Z",
  all_day: false,
  timezone: "UTC",
  access: "owner",
  attendees: [],
  video_meeting: true,
  meeting,
  my_response: null,
} as unknown as CalendarEvent;

function show(node: React.ReactNode, answer: unknown = {}) {
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify(answer), { status: 200, headers: { "Content-Type": "application/json" } }),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
  return { fetchMock: fetchMock as ReturnType<typeof vi.fn>, user: userEvent.setup() };
}

describe("invitation text", () => {
  it("has the link, the code and how to get in", () => {
    const text = invitationText(event, "Thu 15 Jan, 09:00–10:00", "Asia/Kolkata");
    expect(text).toContain("Kickoff\nThu 15 Jan, 09:00–10:00 (Asia/Kolkata)");
    expect(text).toContain(meeting.join_url);
    expect(text).toContain("abc-defg-hij");
    expect(text).toContain("Instaviv account");
    expect(text).not.toContain("Where:");
  });

  it("knows when an event outlasts the meeting", () => {
    expect(isLongerThanMeeting(event)).toBe(false);
    expect(isLongerThanMeeting({ ...event, end_at: "2099-01-15T10:30:00Z" })).toBe(true);
  });
});

describe("meeting section", () => {
  it("links to the meeting", () => {
    show(<MeetingSection event={event} onChanged={() => {}} />);
    expect(screen.getByRole("link", { name: "Join meeting" })).toHaveAttribute("href", meeting.join_url);
  });

  it("lets the organizer create the link for one date of a series", async () => {
    const onChanged = vi.fn();
    const date = {
      ...event,
      meeting: null,
      is_recurring: true,
      recurring_event_id: "e1",
      original_start_at: "2099-01-22T09:00:00Z",
    };
    const { fetchMock, user } = show(<MeetingSection event={date} onChanged={onChanged} />, { ...date, meeting });
    await user.click(screen.getByRole("button", { name: "Create meeting link" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ meeting })));
    expect(String(fetchMock.mock.calls[0][0])).toContain("/events/e1/meeting?occurrence=20990122T090000Z");
  });

  it("gives an invited person no organizer controls", () => {
    show(<MeetingSection event={{ ...event, access: "invited", meeting: null }} onChanged={() => {}} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText(/organizer hasn't created the link/)).toBeInTheDocument();
  });
});

describe("replying", () => {
  it("is offered only to invited people", () => {
    show(<ResponseButtons event={event} onChanged={() => {}} />);
    expect(screen.queryByText("Going?")).not.toBeInTheDocument();
  });

  it("sends the answer and keeps the shown date", async () => {
    const onChanged = vi.fn();
    const invited = { ...event, access: "invited", my_response: "needs_action" } as CalendarEvent;
    const { fetchMock, user } = show(<ResponseButtons event={invited} onChanged={onChanged} />, {
      my_response: "accepted",
      attendees: [],
      start_at: "another date",
    });
    await user.click(screen.getByRole("button", { name: "Yes" }));
    await waitFor(() =>
      expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ my_response: "accepted", start_at: event.start_at })),
    );
    expect(String(fetchMock.mock.calls[0][0])).toContain("/events/e1/response");
  });
});
