import Link from "next/link";

import { Card, cx, PageHeader, SeverityPill, StatusPill } from "@/components/ui";
import { bySeverity, data, DATA_DATE, dayNumber, fmtDate, shortParty } from "@/lib/data";

export const metadata = { title: "Submittals · Coordo" };

export default function SubmittalsPage() {
  const issuesFor = (id: string) =>
    data.conflicts
      .filter((c) => c.sources.some((s) => s.kind === "submittal" && s.external_id === id))
      .sort(bySeverity);

  return (
    <div className="px-6 py-6">
      <PageHeader
        title="Submittal register"
        subtitle="Approval status against the schedule. Overdue means the required approval date is before the data date."
      />
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-100 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-5 py-2.5">ID</th>
                <th className="px-3 py-2.5">Submittal</th>
                <th className="px-3 py-2.5">From</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Submitted</th>
                <th className="px-3 py-2.5 text-right">Required</th>
                <th className="px-3 py-2.5 text-right">Approved</th>
                <th className="px-3 py-2.5">Holds up</th>
                <th className="px-5 py-2.5">Issues</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.submittals.map((s) => {
                const overdue = s.status !== "approved" && s.required && dayNumber(s.required) < DATA_DATE;
                const late = s.approved && s.required && dayNumber(s.approved) > dayNumber(s.required);
                const issues = issuesFor(s.id);
                const drawingIssues = issues.filter((c) => c.type === "shop_drawing").length;
                return (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3 font-mono text-xs whitespace-nowrap text-slate-500">{s.id}</td>
                    <td className="px-3 py-3 font-medium text-slate-800">{s.name}</td>
                    <td className="px-3 py-3 text-xs text-slate-500">{shortParty(s.party)}</td>
                    <td className="px-3 py-3">
                      <StatusPill status={s.status} />
                      {overdue && <span className="ml-2 text-xs font-semibold text-rose-600">Overdue</span>}
                    </td>
                    <td className="px-3 py-3 text-right text-xs text-slate-600 tabular-nums">{fmtDate(s.submitted)}</td>
                    <td className="px-3 py-3 text-right text-xs text-slate-600 tabular-nums">{fmtDate(s.required)}</td>
                    <td className={cx("px-3 py-3 text-right text-xs tabular-nums", late ? "font-semibold text-rose-600" : "text-slate-600")}>
                      {fmtDate(s.approved)}
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1">
                        {s.activities.map((id) => (
                          <Link key={id} href={`/schedule?activity=${id}`} className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 hover:bg-indigo-100 hover:text-indigo-700">
                            {id}
                          </Link>
                        ))}
                      </div>
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {issues[0] && <SeverityPill severity={issues[0].severity} />}
                        {issues.length > 0 && <span className="text-xs text-slate-500">{issues.length}</span>}
                        {drawingIssues > 0 && (
                          <Link href="/drawings" className="rounded bg-rose-50 px-1.5 py-0.5 text-[11px] font-medium text-rose-700 hover:bg-rose-100">
                            {drawingIssues} drawing discrepancies
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
