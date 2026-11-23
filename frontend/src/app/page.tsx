import Link from "next/link";
import type { ReactNode } from "react";

import { Card, cx, PageHeader, SEVERITY_DOT, SeverityPill } from "@/components/ui";
import {
  bySeverity,
  CATEGORY_LABEL,
  data,
  DATA_DATE,
  dayNumber,
  fmtDate,
  fmtLongDate,
  SEVERITY_ORDER,
} from "@/lib/data";
import type { Conflict } from "@/lib/types";

function issueHref(issue: Conflict) {
  return issue.type === "shop_drawing" ? `/drawings?issue=${issue.id}` : `/issues?issue=${issue.id}`;
}

export default function OverviewPage() {
  const conflicts = [...data.conflicts].sort(bySeverity);
  const severityCounts = SEVERITY_ORDER.map((severity) => ({
    severity,
    count: conflicts.filter((c) => c.severity === severity).length,
  }));
  const categories = (Object.keys(CATEGORY_LABEL) as Conflict["type"][]).map((type) => ({
    type,
    label: CATEGORY_LABEL[type],
    count: conflicts.filter((c) => c.type === type).length,
  }));
  const maxCategory = Math.max(1, ...categories.map((c) => c.count));

  const open = data.activities.filter((a) => a.status !== "complete");
  const critical = open.filter((a) => a.critical);
  const negative = open.filter((a) => (a.total_float ?? 0) < 0);
  const done = data.activities.filter((a) => a.status === "complete").length;
  const overdue = data.submittals.filter(
    (s) => s.status !== "approved" && s.required && dayNumber(s.required) < DATA_DATE,
  );
  const shopSheets = data.sheets.filter((s) => s.role === "shop");
  const drawingIssues = conflicts.filter((c) => c.type === "shop_drawing");
  const milestones = data.activities.filter((a) => a.milestone && a.status !== "complete");
  const progress = Math.round((done / data.activities.length) * 100);

  return (
    <div className="px-6 py-6">
      <PageHeader
        title={data.project.name}
        subtitle={`${data.project.note} · ${fmtLongDate(data.project.start)} to ${fmtLongDate(
          data.project.finish,
        )} · status as of ${fmtLongDate(data.project.data_date)}`}
      />

      {(data.errors?.length || data.warnings.length) > 0 && <ImportReport />}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Open issues" value={conflicts.length} href="/issues">
          <div className="mt-3 flex h-2 overflow-hidden rounded-full bg-slate-100">
            {severityCounts.map(({ severity, count }) => (
              <div key={severity} className={SEVERITY_DOT[severity]} style={{ width: `${(count / Math.max(conflicts.length, 1)) * 100}%` }} />
            ))}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-3 text-xs text-slate-500">
            {severityCounts.map(({ severity, count }) => (
              <span key={severity} className="capitalize">
                {count} {severity}
              </span>
            ))}
          </div>
        </Stat>
        <Stat label="Critical path" value={critical.length} suffix="activities" href="/schedule">
          <p className="mt-3 text-xs text-slate-500">
            <span className="font-semibold text-rose-600">{negative.length}</span> with negative float: the
            logic cannot be met as scheduled.
          </p>
        </Stat>
        <Stat label="Shop drawings reviewed" value={shopSheets.reduce((n, s) => n + s.member_count, 0)} suffix="members" href="/drawings">
          <p className="mt-3 text-xs text-slate-500">
            {shopSheets.length === 0 ? (
              "No shop drawings in this project."
            ) : (
              <>
                <span className="font-semibold text-rose-600">{drawingIssues.length}</span> discrepancies on{" "}
                {shopSheets.length} shop drawing sheets.
              </>
            )}
          </p>
        </Stat>
        <Stat label="Progress" value={`${progress}%`} suffix="of activities complete" href="/schedule">
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100">
            <div className="h-full rounded-full bg-indigo-500" style={{ width: `${progress}%` }} />
          </div>
          <p className="mt-2 text-xs text-slate-500">
            {overdue.length} submittals overdue for approval.
          </p>
        </Stat>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_380px]">
        <Card title="Needs attention" action={<Link href="/issues" className="text-xs font-medium text-indigo-600 hover:underline">All issues</Link>}>
          <ul className="divide-y divide-slate-100">
            {conflicts.slice(0, 8).map((issue) => (
              <li key={issue.id}>
                <Link href={issueHref(issue)} className="flex items-start gap-3 px-5 py-3 hover:bg-slate-50">
                  <SeverityPill severity={issue.severity} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-slate-800">{issue.title}</div>
                    <div className="mt-0.5 truncate text-xs text-slate-500">
                      {CATEGORY_LABEL[issue.type]} · {issue.rule_id}
                      {issue.downstream_ids.length > 0 && ` · ${issue.downstream_ids.length} activities downstream`}
                    </div>
                  </div>
                  {issue.slip_days !== null && (
                    <span className="shrink-0 text-xs font-semibold text-rose-600 tabular-nums">{issue.slip_days}d</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-6">
          <Card title="Issues by category">
            <div className="space-y-3 p-5">
              {categories.map((category) => (
                <div key={category.type}>
                  <div className="flex justify-between text-sm">
                    <span className="text-slate-700">{category.label}</span>
                    <span className="font-semibold text-slate-900 tabular-nums">{category.count}</span>
                  </div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100">
                    <div
                      className={cx(
                        "h-full rounded-full",
                        category.type === "shop_drawing" ? "bg-rose-500" : category.type === "procurement" ? "bg-amber-400" : "bg-indigo-500",
                      )}
                      style={{ width: `${(category.count / maxCategory) * 100}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card title="Upcoming milestones">
            <ul className="divide-y divide-slate-100 text-sm">
              {milestones.map((m) => (
                <li key={m.id}>
                  <Link href={`/schedule?activity=${m.id}`} className="flex items-center gap-3 px-5 py-2.5 hover:bg-slate-50">
                    <span className={cx("h-2.5 w-2.5 rotate-45", m.critical ? "bg-rose-500" : "bg-slate-700")} />
                    <span className="flex-1 truncate text-slate-700">{m.name}</span>
                    <span className="text-xs text-slate-500 tabular-nums">{fmtDate(m.finish)}</span>
                    <span
                      className={cx(
                        "w-12 text-right text-xs tabular-nums",
                        (m.total_float ?? 0) <= 0 ? "font-semibold text-rose-600" : "text-slate-400",
                      )}
                    >
                      {m.total_float ?? "—"}d
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function ImportReport() {
  const errors = data.errors ?? [];
  return (
    <details className="mb-6 rounded-xl border border-amber-200 bg-amber-50 px-5 py-3 text-sm text-amber-900">
      <summary className="cursor-pointer font-medium">
        Import report: {errors.length} errors, {data.warnings.length} warnings. Findings may be
        incomplete where a file or page could not be read.
      </summary>
      <ul className="mt-2 max-h-64 space-y-1 overflow-auto font-mono text-xs">
        {errors.map((error) => (
          <li key={`e-${error}`} className="text-rose-700">
            {error}
          </li>
        ))}
        {data.warnings.map((warning) => (
          <li key={`w-${warning}`}>{warning}</li>
        ))}
      </ul>
    </details>
  );
}

function Stat({
  label,
  value,
  suffix,
  href,
  children,
}: {
  label: string;
  value: number | string;
  suffix?: string;
  href: string;
  children?: ReactNode;
}) {
  return (
    <Link href={href} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-200 hover:shadow">
      <div className="text-xs font-medium tracking-wide text-slate-500 uppercase">{label}</div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">{value}</span>
        {suffix && <span className="text-sm text-slate-500">{suffix}</span>}
      </div>
      {children}
    </Link>
  );
}
