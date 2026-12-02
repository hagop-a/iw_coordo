// Client for the Coordo assistant API (backend/app/api/assistant.py). The assistant explains the
// issues the rule engine found; it never detects issues or computes dates itself.
import type { Severity } from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export interface CitedIssue {
  id: string;
  rule_id: string;
  type: "sequence" | "procurement" | "shop_drawing";
  severity: Severity;
  title: string;
}

export interface CitedRecord {
  id: string;
  kind: string;
  label: string;
  source_ref: string;
}

export interface ChatReply {
  answer: string;
  issues: CitedIssue[];
  records: CitedRecord[];
  model: string;
  used_fallback: boolean;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface AssistantStatus {
  project: string | null;
  issue_count: number;
  data_date: string | null;
  providers: string[];
  claude_key_set: boolean;
}

export class AssistantError extends Error {}

const START_API = "cd backend && .venv/bin/uvicorn app.main:app --reload";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new AssistantError(
      `Can't reach the Coordo API at ${API_URL}. Start it with: ${START_API}`,
    );
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : response.statusText;
    throw new AssistantError(detail || `The API returned ${response.status}.`);
  }
  return response.json() as Promise<T>;
}

export function askAssistant(question: string, history: ChatTurn[], issueId?: string) {
  return call<ChatReply>("/ai/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, history, issue_id: issueId ?? null }),
  });
}

export function assistantStatus() {
  return call<AssistantStatus>("/ai/status");
}

export function issueHref(issue: { id: string; type: string }) {
  return issue.type === "shop_drawing" ? `/drawings?issue=${issue.id}` : `/issues?issue=${issue.id}`;
}

export function recordHref(record: CitedRecord): string | null {
  switch (record.kind) {
    case "activity":
      return `/schedule?activity=${record.id}`;
    case "submittal":
      return "/submittals";
    case "procurement_item":
      return "/procurement";
    default:
      return null;
  }
}
