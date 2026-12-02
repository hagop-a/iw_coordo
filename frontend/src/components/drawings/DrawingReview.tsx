"use client";

import Link from "next/link";
import { useState } from "react";
import type { ReactNode } from "react";

import { AssistantChat } from "@/components/assistant/AssistantChat";
import { DrawingCrop, SheetViewer } from "@/components/drawings/DrawingCrop";
import { Card, cx, PageHeader, SeverityPill } from "@/components/ui";
import { activityById, bySeverity, data, fmtLongDate, sheetOf } from "@/lib/data";
import type { Conflict, Source } from "@/lib/types";

const drawingIssues = data.conflicts.filter((c) => c.type === "shop_drawing").sort(bySeverity);

const ATTRIBUTE_LABEL: Record<string, string> = {
  size: "Section",
  top_of_steel: "Top of steel",
  camber: "Camber",
  member: "Member",
};

function memberSource(conflict: Conflict, kind: "design_member" | "shop_member"): Source | undefined {
  return conflict.sources.find((s) => s.kind === kind);
}

export function DrawingReview({ initialIssue }: { initialIssue?: string }) {
  if (data.sheets.length === 0) {
    return (
      <div className="px-6 py-6">
        <PageHeader title="Shop drawing review" />
        <Card>
          <p className="p-6 text-sm text-slate-500">
            This project has no drawings. Put the engineer&apos;s framing plans in a design/ folder and
            the fabricator&apos;s erection drawings in a shop/ folder, then export the project again.
          </p>
        </Card>
      </div>
    );
  }
  return <Review initialIssue={initialIssue} />;
}

function Review({ initialIssue }: { initialIssue?: string }) {
  const [activeId, setActiveId] = useState<string | null>(
    drawingIssues.find((c) => c.id === initialIssue)?.id ?? drawingIssues[0]?.id ?? null,
  );
  const active = drawingIssues.find((c) => c.id === activeId) ?? null;
  const submittal = data.submittals.find((s) => s.id === active?.facts.submittal);
  const [sheetName, setSheetName] = useState<string>(
    (active && sheetOf(memberSource(active, "shop_member") ?? memberSource(active, "design_member")!)?.sheet) ??
      data.sheets[0].sheet,
  );
  const sheet = data.sheets.find((s) => s.sheet === sheetName) ?? data.sheets[0];

  const select = (id: string) => {
    setActiveId(id);
    const issue = drawingIssues.find((c) => c.id === id);
    const source = issue && (memberSource(issue, "shop_member") ?? memberSource(issue, "design_member"));
    const target = source && sheetOf(source);
    if (target) setSheetName(target.sheet);
  };

  const markers = drawingIssues.flatMap((issue) =>
    issue.sources
      .filter((s) => s.bbox && sheetOf(s)?.sheet === sheet.sheet)
      .map((s) => ({ id: issue.id, bbox: s.bbox!, label: issue.title })),
  );

  const designSheets = data.sheets.filter((s) => s.role === "design");
  const shopSheets = data.sheets.filter((s) => s.role === "shop");
  const checked = shopSheets.reduce((sum, s) => sum + s.member_count, 0);

  return (
    <div className="px-6 py-6">
      <PageHeader
        title="Shop drawing review"
        subtitle={
          <>
            {submittal ? `${submittal.id} · ${submittal.name}` : "Shop drawings"} checked against the
            structural framing plans. {checked} members compared on {shopSheets.length} sheets.
          </>
        }
      >
        <div className="flex gap-2 text-xs">
          <span className="rounded-full bg-sky-50 px-3 py-1 font-medium text-sky-700">
            Design: {designSheets.map((s) => s.sheet).join(", ")}
          </span>
          <span className="rounded-full bg-rose-50 px-3 py-1 font-medium text-rose-700">
            Shop: {shopSheets.map((s) => s.sheet).join(", ")}
          </span>
        </div>
      </PageHeader>

      <div className="grid gap-6 xl:grid-cols-[340px_1fr]">
        <Card title={`Discrepancies (${drawingIssues.length})`}>
          <ul className="divide-y divide-slate-100">
            {drawingIssues.map((issue) => (
              <li key={issue.id}>
                <button
                  onClick={() => select(issue.id)}
                  className={cx(
                    "w-full px-4 py-3 text-left transition",
                    issue.id === activeId ? "bg-indigo-50/70" : "hover:bg-slate-50",
                  )}
                >
                  <div className="flex items-center gap-2">
                    <SeverityPill severity={issue.severity} />
                    <span className="font-mono text-[11px] text-slate-400">{issue.rule_id}</span>
                    <span className="ml-auto text-xs text-slate-400">Level {String(issue.facts.level)}</span>
                  </div>
                  <div className="mt-1.5 text-sm font-medium text-slate-800">{issue.rule}</div>
                  <div className="mt-0.5 text-xs text-slate-500">
                    {String(issue.facts.location)}
                    {issue.facts.shop_mark ? ` · mark ${issue.facts.shop_mark}` : ""}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        {active ? (
          <IssueDetail issue={active} />
        ) : (
          <Card>
            <p className="p-6 text-sm text-slate-500">
              No discrepancies: every shop drawing member matches the design drawings.
            </p>
          </Card>
        )}
      </div>

      <Card
        className="mt-6"
        title="Sheets"
        action={
          <div className="flex flex-wrap gap-1">
            {data.sheets.map((s) => (
              <button
                key={s.sheet}
                onClick={() => setSheetName(s.sheet)}
                className={cx(
                  "rounded-md px-2.5 py-1 text-xs font-medium",
                  s.sheet === sheet.sheet
                    ? s.role === "design"
                      ? "bg-sky-600 text-white"
                      : "bg-rose-600 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200",
                )}
              >
                {s.sheet}
              </button>
            ))}
          </div>
        }
      >
        <div className="p-4">
          <div className="mb-3 text-sm text-slate-500">
            {sheet.role === "design" ? "Structural framing plan" : "Erection plan"}, level {sheet.level} ·{" "}
            {sheet.document}, page {sheet.page} · {sheet.member_count} members read
            {markers.length > 0 && ` · ${markers.length} flagged, click one to open it`}
          </div>
          <SheetViewer sheet={sheet} markers={markers} activeId={activeId} onSelect={select} />
        </div>
      </Card>
    </div>
  );
}

function IssueDetail({ issue }: { issue: Conflict }) {
  const design = memberSource(issue, "design_member");
  const shop = memberSource(issue, "shop_member");
  const designSheet = design && sheetOf(design);
  const shopSheet = shop && sheetOf(shop);
  const attribute = ATTRIBUTE_LABEL[String(issue.facts.attribute)] ?? "Value";
  const downstream = issue.downstream_ids.map((id) => activityById.get(id)).filter(Boolean);
  const milestones = downstream.filter((a) => a!.milestone);
  const directly = issue.activity_ids.map((id) => activityById.get(id)).filter(Boolean);

  return (
    <div className="space-y-6">
      <Card>
        <div className="p-5">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityPill severity={issue.severity} />
            <span className="font-mono text-xs text-slate-400">{issue.rule_id}</span>
            <span className="text-xs text-slate-400">{issue.rule}</span>
          </div>
          <h2 className="mt-2 text-lg font-semibold text-slate-900">{issue.title}</h2>

          <div className="mt-5 grid gap-4 md:grid-cols-2">
            <Panel label="Design intent" tone="design" source={design}>
              {design && designSheet ? (
                <DrawingCrop sheet={designSheet} bbox={design.bbox!} tone="design" />
              ) : (
                <Missing text="This member is not on the design drawings." />
              )}
            </Panel>
            <Panel label="Shop drawing" tone="shop" source={shop}>
              {shop && shopSheet ? (
                <DrawingCrop sheet={shopSheet} bbox={shop.bbox!} tone="shop" />
              ) : (
                <Missing text={`No member at ${issue.facts.location} on ${issue.facts.shop_sheet}.`} />
              )}
            </Panel>
          </div>

          <div className="mt-5 grid gap-px overflow-hidden rounded-lg border border-slate-200 bg-slate-200 text-sm sm:grid-cols-3">
            <Value label={attribute} value="" heading />
            <Value label="Design" value={issue.facts.design_value} tone="design" />
            <Value label="Shop drawing" value={issue.facts.shop_value} tone="shop" />
          </div>

          <div className="mt-5 border-t border-slate-100 pt-4">
            <AssistantChat key={issue.id} issueId={issue.id} variant="inline" />
          </div>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Required action">
          <div className="space-y-3 p-5 text-sm text-slate-700">
            <p>{issue.blocking_action}</p>
            {issue.parties.length > 0 && (
              <p className="text-xs text-slate-500">Responsible: {issue.parties.join(", ")}</p>
            )}
            <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
              <div className="mb-1 font-semibold text-slate-600">Sources</div>
              {issue.sources.map((s) => (
                <div key={`${s.kind}-${s.external_id}`}>
                  {s.kind.replace("_", " ")}: <span className="font-mono">{s.external_id}</span> — {s.source_ref}
                </div>
              ))}
            </div>
          </div>
        </Card>
        <Card title="Schedule impact">
          <div className="space-y-3 p-5 text-sm text-slate-700">
            <p>
              Holds up{" "}
              {directly.map((a) => (
                <Link key={a!.id} href={`/schedule?activity=${a!.id}`} className="font-medium text-indigo-600 hover:underline">
                  {a!.id} {a!.name}
                </Link>
              ))}{" "}
              and <span className="font-semibold">{downstream.length}</span> activities after it
              {milestones.length > 0 && <>, including {milestones.length} milestones</>}.
            </p>
            <ul className="space-y-1">
              {milestones.slice(0, 5).map((m) => (
                <li key={m!.id} className="flex items-center gap-2 text-xs">
                  <span className="h-2 w-2 rotate-45 bg-slate-700" />
                  <span className="font-medium text-slate-700">{m!.name}</span>
                  <span className="text-slate-400">{fmtLongDate(m!.finish)}</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>
    </div>
  );
}

function Panel({
  label,
  tone,
  source,
  children,
}: {
  label: string;
  tone: "design" | "shop";
  source?: Source;
  children: ReactNode;
}) {
  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-xs">
        <span className={cx("font-semibold", tone === "design" ? "text-sky-700" : "text-rose-700")}>{label}</span>
        {source && <span className="truncate text-slate-400">{source.name}</span>}
      </div>
      {children}
    </div>
  );
}

function Missing({ text }: { text: string }) {
  return (
    <div className="grid aspect-[3/2] place-items-center rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-sm text-slate-500">
      {text}
    </div>
  );
}

function Value({
  label,
  value,
  tone,
  heading,
}: {
  label: string;
  value: unknown;
  tone?: "design" | "shop";
  heading?: boolean;
}) {
  return (
    <div className="bg-white px-4 py-3">
      <div className="text-xs text-slate-400">{heading ? "Compared" : label}</div>
      <div
        className={cx(
          "mt-0.5 text-base font-semibold",
          heading ? "text-slate-800" : tone === "design" ? "text-sky-700" : "text-rose-700",
        )}
      >
        {heading ? label : value === null || value === undefined ? "Not shown" : String(value)}
      </div>
    </div>
  );
}
