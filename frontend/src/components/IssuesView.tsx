"use client";

import Link from "next/link";
import { useState } from "react";

import { AssistantChat } from "@/components/assistant/AssistantChat";
import { Card, cx, PageHeader, Segmented, SeverityPill } from "@/components/ui";
import { activityById, bySeverity, CATEGORY_LABEL, data, fmtDate, SEVERITY_ORDER } from "@/lib/data";
import type { Conflict, Severity } from "@/lib/types";

type Category = Conflict["type"] | "all";

export function IssuesView({ initialIssue }: { initialIssue?: string }) {
  const [category, setCategory] = useState<Category>("all");
  const [severities, setSeverities] = useState<Set<Severity>>(new Set(SEVERITY_ORDER));
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(initialIssue ?? null);

  const needle = query.trim().toLowerCase();
  const issues = [...data.conflicts]
    .sort(bySeverity)
    .filter((c) => category === "all" || c.type === category)
    .filter((c) => severities.has(c.severity))
    .filter(
      (c) =>
        !needle ||
        c.title.toLowerCase().includes(needle) ||
        c.rule_id.toLowerCase().includes(needle) ||
        c.parties.some((p) => p.toLowerCase().includes(needle)),
    );

  return (
    <div className="px-6 py-6">
      <PageHeader
        title="Issues"
        subtitle="Every finding is produced by a deterministic rule and cites the records and drawings it rests on."
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search issues, rules, parties"
          className="w-72 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm outline-none focus:border-indigo-400"
        />
        <Segmented
          value={category}
          onChange={setCategory}
          options={[
            { value: "all", label: "All" },
            { value: "shop_drawing", label: CATEGORY_LABEL.shop_drawing },
            { value: "sequence", label: CATEGORY_LABEL.sequence },
            { value: "procurement", label: CATEGORY_LABEL.procurement },
          ]}
        />
        <div className="flex gap-1">
          {SEVERITY_ORDER.map((severity) => (
            <button
              key={severity}
              onClick={() =>
                setSeverities((current) => {
                  const next = new Set(current);
                  if (next.has(severity)) next.delete(severity);
                  else next.add(severity);
                  return next;
                })
              }
              className={cx("transition", !severities.has(severity) && "opacity-35 grayscale")}
            >
              <SeverityPill severity={severity} />
            </button>
          ))}
        </div>
        <span className="ml-auto text-sm text-slate-500">{issues.length} shown</span>
      </div>

      <Card>
        <div className="grid grid-cols-[110px_72px_1fr_180px_70px] gap-3 border-b border-slate-100 px-5 py-2.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
          <span>Severity</span>
          <span>Rule</span>
          <span>Finding</span>
          <span>Parties</span>
          <span className="text-right">Slip</span>
        </div>
        <ul className="divide-y divide-slate-100">
          {issues.map((issue) => (
            <li key={issue.id}>
              <button
                onClick={() => setOpen(open === issue.id ? null : issue.id)}
                className={cx(
                  "grid w-full grid-cols-[110px_72px_1fr_180px_70px] items-center gap-3 px-5 py-3 text-left text-sm transition",
                  open === issue.id ? "bg-indigo-50/60" : "hover:bg-slate-50",
                )}
              >
                <span>
                  <SeverityPill severity={issue.severity} />
                </span>
                <span className="font-mono text-xs text-slate-500">{issue.rule_id}</span>
                <span className="min-w-0">
                  <span className="block truncate font-medium text-slate-800">{issue.title}</span>
                  <span className="block truncate text-xs text-slate-400">{issue.rule}</span>
                </span>
                <span className="truncate text-xs text-slate-500">{issue.parties.join(", ") || "—"}</span>
                <span className="text-right text-xs font-semibold text-rose-600 tabular-nums">
                  {issue.slip_days !== null ? `${issue.slip_days}d` : ""}
                </span>
              </button>
              {open === issue.id && <IssueBody issue={issue} />}
            </li>
          ))}
        </ul>
      </Card>

      {data.skipped.length > 0 && (
        <p className="mt-4 text-xs text-slate-500">
          Checks that could not run for missing data:{" "}
          {data.skipped.map((s) => `${s.rule_id} ${s.item_id} (${s.reason})`).join("; ")}.
        </p>
      )}
    </div>
  );
}

function IssueBody({ issue }: { issue: Conflict }) {
  const facts = Object.entries(issue.facts).filter(([, value]) => value !== null && value !== "");
  return (
    <div className="grid gap-6 border-t border-indigo-100 bg-indigo-50/30 px-5 py-4 text-sm md:grid-cols-3">
      <div className="md:col-span-2">
        {issue.blocking_action && (
          <>
            <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Required action</div>
            <p className="mt-1 text-slate-800">{issue.blocking_action}</p>
          </>
        )}
        {issue.latest_feasible_date && (
          <p className="mt-2 text-slate-600">Latest feasible date: {fmtDate(issue.latest_feasible_date)}</p>
        )}
        <div className="mt-4 text-xs font-semibold tracking-wide text-slate-500 uppercase">Computed facts</div>
        <dl className="mt-1 grid grid-cols-2 gap-x-6 gap-y-1 text-xs sm:grid-cols-3">
          {facts.map(([key, value]) => (
            <div key={key}>
              <dt className="text-slate-400">{key.replaceAll("_", " ")}</dt>
              <dd className="text-slate-700">{String(value)}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div>
        <div className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Sources</div>
        <ul className="mt-1 space-y-1 text-xs text-slate-600">
          {issue.sources.map((s) => (
            <li key={`${s.kind}-${s.external_id}`}>
              <span className="font-mono">{s.external_id}</span> {s.name && `· ${s.name}`}
              <div className="text-slate-400">{s.source_ref}</div>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          {issue.type === "shop_drawing" && (
            <Link href={`/drawings?issue=${issue.id}`} className="rounded-md bg-indigo-600 px-2.5 py-1 font-medium text-white">
              Open drawings
            </Link>
          )}
          {issue.activity_ids.slice(0, 3).map((id) => (
            <Link key={id} href={`/schedule?activity=${id}`} className="rounded-md bg-white px-2.5 py-1 font-medium text-indigo-700 ring-1 ring-indigo-200">
              {id} {activityById.get(id)?.name}
            </Link>
          ))}
        </div>
        {issue.downstream_ids.length > 0 && (
          <p className="mt-3 text-xs text-slate-500">{issue.downstream_ids.length} activities downstream.</p>
        )}
      </div>
      <div className="border-t border-indigo-100 pt-4 md:col-span-3">
        <AssistantChat key={issue.id} issueId={issue.id} variant="inline" />
      </div>
    </div>
  );
}
