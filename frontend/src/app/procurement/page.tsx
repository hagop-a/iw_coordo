import Link from "next/link";

import { Card, cx, PageHeader, SeverityPill } from "@/components/ui";
import { activityById, bySeverity, data, DATA_DATE, dayNumber, fmtDate, monthLabel } from "@/lib/data";

export const metadata = { title: "Procurement · Coordo" };

export default function ProcurementPage() {
  if (data.procurement.length === 0) {
    return (
      <div className="px-6 py-6">
        <PageHeader title="Long-lead procurement" />
        <Card>
          <p className="p-6 text-sm text-slate-500">This project has no procurement log (procurement.csv).</p>
        </Card>
      </div>
    );
  }
  // The bars only place dates the export already holds. When an item has no delivery date,
  // the bar ends at the projected arrival PROC-01 computed, read from that conflict's facts.
  const rows = data.procurement.map((item) => {
    const issues = data.conflicts
      .filter((c) => c.sources.some((s) => s.kind === "procurement_item" && s.external_id === item.id))
      .sort(bySeverity);
    const projected = issues.find((c) => c.rule_id === "PROC-01")?.facts.projected_arrival as string | undefined;
    const install = item.install_activity ? activityById.get(item.install_activity) : undefined;
    return { item, issues, arrival: item.delivery ?? projected ?? null, install };
  });

  const days = rows.flatMap(({ item, arrival, install }) =>
    [item.ordered, arrival, item.required_on_site, install?.start].filter(Boolean).map((d) => dayNumber(d!)),
  );
  const min = Math.min(...days, DATA_DATE) - 10;
  const max = Math.max(...days, DATA_DATE) + 10;
  const pos = (day: number) => `${((day - min) / (max - min)) * 100}%`;
  const ticks: number[] = [];
  for (let day = min; day <= max; day++) {
    const date = new Date(day * 86_400_000);
    if (date.getUTCDate() === 1) ticks.push(day);
  }

  return (
    <div className="px-6 py-6">
      <PageHeader
        title="Long-lead procurement"
        subtitle="Order, delivery, and the date each item is needed on site, against its install activity."
      />
      <Card>
        <div className="grid grid-cols-[240px_1fr_150px] items-end gap-4 border-b border-slate-100 px-5 py-2.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase">
          <span>Item</span>
          <div className="relative h-4">
            {ticks.map((day) => (
              <span key={day} className="absolute -translate-x-1/2 font-normal normal-case" style={{ left: pos(day) }}>
                {monthLabel(day).slice(0, 3)}
              </span>
            ))}
          </div>
          <span>Status</span>
        </div>
        <ul className="divide-y divide-slate-100">
          {rows.map(({ item, issues, arrival, install }) => {
            const start = item.ordered ?? data.project.data_date;
            const late = issues.length > 0;
            return (
              <li key={item.id} className="grid grid-cols-[240px_1fr_150px] items-center gap-4 px-5 py-3">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-slate-800">{item.name}</div>
                  <div className="text-xs text-slate-400">
                    {item.id} · {item.lead_time_days}-day lead · {item.submittal ?? "no submittal"}
                  </div>
                </div>
                <div className="relative h-8">
                  {ticks.map((day) => (
                    <span key={day} className="absolute top-0 h-full border-l border-slate-100" style={{ left: pos(day) }} />
                  ))}
                  <span className="absolute top-0 h-full border-l-2 border-dashed border-indigo-400" style={{ left: pos(DATA_DATE) }} />
                  {arrival && (
                    <div
                      className={cx(
                        "absolute top-1/2 h-2.5 -translate-y-1/2 rounded-full",
                        late ? "bg-amber-400" : "bg-emerald-400",
                        !item.ordered && "opacity-60 [background-image:repeating-linear-gradient(45deg,transparent,transparent_4px,rgba(255,255,255,.6)_4px,rgba(255,255,255,.6)_8px)]",
                      )}
                      style={{ left: pos(dayNumber(start)), width: `calc(${pos(dayNumber(arrival))} - ${pos(dayNumber(start))})` }}
                      title={`${item.ordered ? "Ordered" : "Not ordered"} ${fmtDate(start)}, arrives ${fmtDate(arrival)}`}
                    />
                  )}
                  {item.required_on_site && (
                    <span
                      className="absolute top-0 h-full w-0.5 bg-rose-500"
                      style={{ left: pos(dayNumber(item.required_on_site)) }}
                      title={`Needed on site ${fmtDate(item.required_on_site)}`}
                    />
                  )}
                  {install?.start && (
                    <span
                      className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-slate-800"
                      style={{ left: pos(dayNumber(install.start)) }}
                      title={`${install.name} starts ${fmtDate(install.start)}`}
                    />
                  )}
                </div>
                <div className="flex flex-col items-start gap-1">
                  {issues[0] ? (
                    <Link href={`/issues?issue=${issues[0].id}`}>
                      <SeverityPill severity={issues[0].severity} />
                    </Link>
                  ) : (
                    <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">On track</span>
                  )}
                  <span className="text-[11px] text-slate-400">
                    Arrives {fmtDate(arrival)} · needed {fmtDate(item.required_on_site)}
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
        <div className="flex flex-wrap gap-4 border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          <span className="inline-flex items-center gap-1.5"><span className="h-2 w-5 rounded-full bg-emerald-400" />Order to arrival</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-2 w-5 rounded-full bg-amber-400" />Has an issue</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-3 w-0.5 bg-rose-500" />Needed on site</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rotate-45 bg-slate-800" />Install starts</span>
          <span className="inline-flex items-center gap-1.5"><span className="h-3 border-l-2 border-dashed border-indigo-400" />Data date</span>
        </div>
      </Card>
    </div>
  );
}
