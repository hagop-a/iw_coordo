"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { Markdown } from "@/components/assistant/Markdown";
import { cx, SeverityPill } from "@/components/ui";
import {
  askAssistant,
  AssistantError,
  assistantStatus,
  issueHref,
  recordHref,
} from "@/lib/assistant";
import type { AssistantStatus, ChatReply, ChatTurn } from "@/lib/assistant";
import { data } from "@/lib/data";

type Message =
  | { role: "user"; content: string }
  | { role: "assistant"; content: string; reply: ChatReply }
  | { role: "error"; content: string };

export const EXPLAIN_QUESTION =
  "Explain this issue: what is wrong, why it matters on site, who needs to act and by when, and what it holds up downstream.";

export function AssistantChat({
  issueId,
  suggestions = [],
  variant = "page",
}: {
  issueId?: string;
  suggestions?: string[];
  variant?: "page" | "inline";
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (messages.length > 0) end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages, busy]);

  async function send(question: string) {
    const text = question.trim();
    if (!text || busy) return;
    const history: ChatTurn[] = messages.flatMap((m) =>
      m.role === "error" ? [] : [{ role: m.role, content: m.content }],
    );
    setMessages((current) => [...current, { role: "user", content: text }]);
    setDraft("");
    setBusy(true);
    try {
      const reply = await askAssistant(text, history, issueId);
      setMessages((current) => [...current, { role: "assistant", content: reply.answer, reply }]);
    } catch (error) {
      const content =
        error instanceof AssistantError ? error.message : "Something went wrong asking the assistant.";
      setMessages((current) => [...current, { role: "error", content }]);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(draft);
  }

  const inline = variant === "inline";

  if (inline && messages.length === 0) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void send(EXPLAIN_QUESTION)}
          className="inline-flex items-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-sky-500 px-3 py-1.5 text-sm font-medium text-white shadow-sm hover:from-indigo-500 hover:to-sky-400"
        >
          <Sparkle />
          Explain with AI
        </button>
        <span className="text-xs text-slate-500">
          Explains the engine&apos;s finding in plain language. It cannot change dates or values.
        </span>
      </div>
    );
  }

  return (
    <div className={cx("flex flex-col", !inline && "min-h-[calc(100vh-11rem)]")}>
      <div className={cx("flex-1 space-y-4", inline ? "pb-3" : "pb-6")}>
        {messages.length === 0 && (
          <Welcome suggestions={suggestions} onPick={(question) => void send(question)} />
        )}
        {messages.map((message, index) => (
          <MessageView key={index} message={message} />
        ))}
        {busy && <Thinking />}
        <div ref={end} />
      </div>

      <form
        onSubmit={submit}
        className={cx(
          "flex items-end gap-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-indigo-400",
          !inline && "sticky bottom-4",
        )}
      >
        <textarea
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send(draft);
            }
          }}
          rows={inline ? 1 : 2}
          maxLength={2000}
          placeholder={inline ? "Ask a follow-up about this issue" : "Ask about this project's issues"}
          className="max-h-40 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm outline-none placeholder:text-slate-400"
        />
        <button
          type="submit"
          disabled={busy || !draft.trim()}
          className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
        >
          Ask
        </button>
      </form>
    </div>
  );
}

function Welcome({ suggestions, onPick }: { suggestions: string[]; onPick: (question: string) => void }) {
  if (suggestions.length === 0) return null;
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white/60 p-5">
      <div className="text-sm font-medium text-slate-700">Try asking</div>
      <div className="mt-3 flex flex-wrap gap-2">
        {suggestions.map((question) => (
          <button
            key={question}
            type="button"
            onClick={() => onPick(question)}
            className="rounded-full bg-white px-3 py-1.5 text-left text-sm text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50"
          >
            {question}
          </button>
        ))}
      </div>
    </div>
  );
}

function MessageView({ message }: { message: Message }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-indigo-600 px-4 py-2 text-sm whitespace-pre-wrap text-white">
          {message.content}
        </div>
      </div>
    );
  }
  if (message.role === "error") {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
        {message.content}
      </div>
    );
  }

  const { reply } = message;
  return (
    <div className="flex gap-3">
      <div className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-sky-400 text-white">
        <Sparkle />
      </div>
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-slate-200 bg-white px-4 py-3 text-sm leading-relaxed text-slate-700 shadow-sm">
        <Markdown text={reply.answer} />

        {reply.issues.length > 0 && (
          <div className="mt-3 border-t border-slate-100 pt-3">
            <div className="mb-1.5 text-[11px] font-semibold tracking-wide text-slate-400 uppercase">
              Issues cited
            </div>
            <ul className="space-y-1">
              {reply.issues.map((issue) => (
                <li key={issue.id}>
                  <Link
                    href={issueHref(issue)}
                    className="flex items-center gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-slate-50"
                  >
                    <SeverityPill severity={issue.severity} />
                    <span className="font-mono text-slate-400">{issue.rule_id}</span>
                    <span className="truncate text-slate-700">{issue.title}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}

        {reply.records.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {reply.records.map((record) => {
              const href = recordHref(record);
              const chip = (
                <span
                  title={record.source_ref ? `${record.label} · ${record.source_ref}` : record.label}
                  className="inline-flex max-w-64 items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-600"
                >
                  <span className="font-mono text-slate-500">{record.id}</span>
                  <span className="truncate">{record.label}</span>
                </span>
              );
              return href ? (
                <Link key={record.id} href={href} className="hover:opacity-80">
                  {chip}
                </Link>
              ) : (
                <span key={record.id}>{chip}</span>
              );
            })}
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400">
          <span>
            Answered by <span className="font-mono">{reply.model}</span>
          </span>
          <span>Dates and values checked against the engine&apos;s findings</span>
          {reply.used_fallback && (
            <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-700">
              Claude was unavailable, so a local model answered. Its explanations are weaker.
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

function Thinking() {
  return (
    <div className="flex items-center gap-3 text-sm text-slate-500">
      <div className="grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-sky-400 text-white">
        <Sparkle />
      </div>
      <span className="flex gap-1">
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.3s]" />
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.15s]" />
        <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400" />
      </span>
      Reading the project&apos;s findings
    </div>
  );
}

export function Sparkle() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="currentColor" aria-hidden>
      <path d="M12 2l1.9 5.6L19.5 9.5l-5.6 1.9L12 17l-1.9-5.6L4.5 9.5l5.6-1.9zM19 14l.9 2.6 2.6.9-2.6.9L19 21l-.9-2.6-2.6-.9 2.6-.9z" />
    </svg>
  );
}

/** Which models will answer, and whether the API is explaining the same project shown here. */
export function AssistantStatusBar() {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    assistantStatus()
      .then(setStatus)
      .catch((reason: unknown) =>
        setError(reason instanceof Error ? reason.message : "The assistant API is not reachable."),
      );
  }, []);

  if (error) {
    return <div className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-800">{error}</div>;
  }
  if (!status) return null;
  const mismatch = status.project !== null && status.project !== data.project.name;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
        Models, in order: <span className="font-mono">{status.providers.join(" → ")}</span>
      </div>
      {!status.claude_key_set && (
        <div className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
          No ANTHROPIC_API_KEY is set, so answers come from the local fallback model if it is
          running. Add the key to .env and restart the API for Claude&apos;s answers.
        </div>
      )}
      {mismatch && (
        <div className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
          The API is explaining {status.project}, but this page shows {data.project.name}. Point
          AI_PROJECT_DATA_DIR at the same exported data the frontend reads.
        </div>
      )}
    </div>
  );
}
