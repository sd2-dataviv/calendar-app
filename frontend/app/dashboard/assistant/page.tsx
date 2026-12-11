"use client";

import { Bot, Check, Loader2, RotateCcw, Send, Sparkles, Square, User } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ProposalCard, type ProposalState } from "@/components/assistant/proposal-card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useMeta } from "@/hooks/queries";
import { useAuth } from "@/hooks/use-auth";
import { errorMessage } from "@/lib/api";
import { MarkdownLite } from "@/lib/markdown-lite";
import { cn } from "@/lib/utils";
import { assistantService } from "@/services";
import type { AssistantProposal } from "@/types";

interface Turn {
  id: string;
  role: "user" | "assistant";
  content: string;
  proposals?: { proposal: AssistantProposal; state: ProposalState }[];
  steps?: string[];
  error?: boolean;
}

interface Live {
  steps: string[];
  draft: string;
  proposals: AssistantProposal[];
  startedAt: number;
}

const EXAMPLES = [
  "What does my day look like tomorrow?",
  "Find a free hour this week for a project review and draft it",
  "Move my next meeting to the afternoon",
  "How much time did I spend in meetings last week?",
  "Add a task to send the invoice by Friday 5pm",
];

const uid = () => Math.random().toString(36).slice(2, 10);
const nowMs = () => Date.now();

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return <span className="tabular-nums">{Math.max(0, Math.round((now - since) / 1000))}s</span>;
}

function Avatar({ role }: { role: Turn["role"] }) {
  return (
    <span
      className={cn(
        "flex size-7 shrink-0 items-center justify-center rounded-full",
        role === "assistant" ? "bg-primary text-primary-foreground" : "bg-muted",
      )}
      aria-hidden
    >
      {role === "assistant" ? <Bot className="size-4" /> : <User className="size-4" />}
    </span>
  );
}

export default function AssistantPage() {
  const { user } = useAuth();
  const { data: meta, isLoading: metaLoading } = useMeta();
  const storageKey = `assistant:${user?.id ?? "anon"}`;
  const [turns, setTurns] = useState<Turn[]>(() => {
    if (typeof window === "undefined") return [];
    try {
      return JSON.parse(sessionStorage.getItem(`assistant:${user?.id ?? "anon"}`) ?? "[]") as Turn[];
    } catch {
      return [];
    }
  });
  const [input, setInput] = useState("");
  const [live, setLive] = useState<Live | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    sessionStorage.setItem(storageKey, JSON.stringify(turns.slice(-40)));
  }, [turns, storageKey]);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, live?.steps.length, live?.draft]);
  useEffect(() => () => abortRef.current?.abort(), []);

  const send = async (text: string) => {
    const content = text.trim();
    if (!content || live) return;
    const history = [...turns, { id: uid(), role: "user" as const, content }];
    setTurns(history);
    setInput("");
    const state: Live = { steps: [], draft: "", proposals: [], startedAt: nowMs() };
    setLive({ ...state });
    const controller = new AbortController();
    abortRef.current = controller;

    let final = "";
    let failed = false;
    try {
      const messages = history.filter((t) => !t.error).map((t) => ({ role: t.role, content: t.content }));
      for await (const ev of assistantService.chat(messages, controller.signal)) {
        if (ev.type === "step") state.draft = "";
        else if (ev.type === "delta") state.draft += ev.content;
        else if (ev.type === "tool") state.steps = [...state.steps, ev.label];
        else if (ev.type === "proposal") state.proposals = [...state.proposals, ev.proposal];
        else if (ev.type === "message") final = ev.content;
        else if (ev.type === "error") {
          final = ev.message;
          failed = true;
        }
        setLive({ ...state });
      }
      if (!final) {
        final = "The answer was cut off. Please try again.";
        failed = true;
      }
    } catch (e) {
      failed = true;
      final = controller.signal.aborted ? "Stopped." : errorMessage(e, "The assistant couldn't be reached.");
    } finally {
      abortRef.current = null;
    }
    setTurns((prev) => [
      ...prev,
      {
        id: uid(),
        role: "assistant",
        content: final,
        error: failed,
        steps: state.steps,
        proposals: state.proposals.map((proposal) => ({ proposal, state: "pending" as const })),
      },
    ]);
    setLive(null);
  };

  const setProposalState = (turnId: string, index: number, s: ProposalState) =>
    setTurns((prev) =>
      prev.map((t) =>
        t.id === turnId && t.proposals
          ? { ...t, proposals: t.proposals.map((p, i) => (i === index ? { ...p, state: s } : p)) }
          : t,
      ),
    );

  if (!metaLoading && meta && !meta.assistant_enabled) {
    return (
      <div className="mx-auto grid max-w-2xl gap-3 py-10 text-center">
        <Sparkles className="mx-auto size-8 text-muted-foreground" />
        <h1 className="text-xl font-semibold">The assistant isn&apos;t set up</h1>
        <p className="text-sm text-muted-foreground">
          Point the server at an Ollama model with tool calling (OLLAMA_URL and OLLAMA_MODEL) to turn it on. Meanwhile,
          “Find a time” in the event dialog suggests free slots.
        </p>
      </div>
    );
  }

  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col gap-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Sparkles className="size-5" /> Assistant
          </h1>
          <p className="text-sm text-muted-foreground">
            Ask about your schedule, find free time, or have it draft events and tasks. It only changes your calendar
            when you confirm a card.
          </p>
        </div>
        {turns.length > 0 && (
          <Button variant="ghost" size="sm" onClick={() => setTurns([])} disabled={!!live}>
            <RotateCcw /> New chat
          </Button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto rounded-xl border bg-card p-4" aria-live="polite">
        {turns.length === 0 && !live && (
          <div className="grid gap-3 py-6">
            <p className="text-sm text-muted-foreground">Try one of these:</p>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <Button key={ex} variant="outline" size="sm" className="h-auto py-1.5 whitespace-normal" onClick={() => send(ex)}>
                  {ex}
                </Button>
              ))}
            </div>
          </div>
        )}
        <ol className="grid gap-5">
          {turns.map((t) => (
            <li key={t.id} className="flex gap-3">
              <Avatar role={t.role} />
              <div className="grid min-w-0 flex-1 gap-2 text-sm">
                {t.steps && t.steps.length > 0 && (
                  <p className="text-xs text-muted-foreground">{t.steps.join(" · ")}</p>
                )}
                <div className={cn(t.error && "text-destructive", t.role === "user" && "whitespace-pre-wrap")}>
                  {t.role === "assistant" ? <MarkdownLite text={t.content} /> : t.content}
                </div>
                {t.proposals?.map((p, i) => (
                  <ProposalCard
                    key={p.proposal.id}
                    proposal={p.proposal}
                    state={p.state}
                    onState={(s) => setProposalState(t.id, i, s)}
                  />
                ))}
              </div>
            </li>
          ))}
          {live && (
            <li className="flex gap-3">
              <Avatar role="assistant" />
              <div className="grid min-w-0 flex-1 gap-2 text-sm">
                <ul className="grid gap-1 text-xs text-muted-foreground">
                  {live.steps.map((s, i) => (
                    <li key={i} className="flex items-center gap-1.5">
                      <Check className="size-3.5" /> {s}
                    </li>
                  ))}
                  <li className="flex items-center gap-1.5">
                    <Loader2 className="size-3.5 animate-spin" />
                    {live.draft ? "Writing" : "Thinking"}… <Elapsed since={live.startedAt} />
                  </li>
                </ul>
                {live.draft && <MarkdownLite text={live.draft} />}
                {live.proposals.map((p) => (
                  <ProposalCard key={p.id} proposal={p} state="pending" onState={() => undefined} />
                ))}
              </div>
            </li>
          )}
        </ol>
        <div ref={endRef} />
      </div>

      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <Textarea
          aria-label="Message the assistant"
          placeholder="e.g. Find 45 minutes with priya@example.com next week"
          value={input}
          rows={2}
          maxLength={4000}
          className="min-h-12 resize-none"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              send(input);
            }
          }}
        />
        {live ? (
          <Button type="button" variant="outline" onClick={() => abortRef.current?.abort()} aria-label="Stop">
            <Square /> Stop
          </Button>
        ) : (
          <Button type="submit" disabled={!input.trim()} aria-label="Send">
            <Send /> Send
          </Button>
        )}
      </form>
      <p className="-mt-2 text-xs text-muted-foreground">
        Runs on your own model server, so answers can take up to a minute.
      </p>
    </div>
  );
}
