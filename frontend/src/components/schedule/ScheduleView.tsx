"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";

import { cx, Segmented, SeverityPill, StatusPill, Toggle } from "@/components/ui";
import {
  activityById,
  conflictsByActivity,
  data,
  DATA_DATE,
  dayNumber,
  fmtDate,
  fromDayNumber,
  monthLabel,
} from "@/lib/data";
import type { Activity, Conflict, Dependency } from "@/lib/types";

const ROW_H = 30;
const HEADER_H = 52;
const COLUMNS = [
  { key: "id", label: "ID", width: 64 },
  { key: "name", label: "Activity", width: 216 },
  { key: "start", label: "Start", width: 82 },
  { key: "finish", label: "Finish", width: 82 },
  { key: "dur", label: "Dur", width: 42 },
  { key: "tf", label: "Float", width: 48 },
] as const;
const TABLE_W = COLUMNS.reduce((sum, column) => sum + column.width, 0);

type Zoom = "week" | "month" | "quarter";
type GroupBy = "party" | "discipline" | "none";
const PX_PER_DAY: Record<Zoom, number> = { week: 16, month: 5, quarter: 2 };

type Row =
  | { kind: "group"; key: string; label: string; activities: Activity[] }
  | { kind: "activity"; activity: Activity };

const violatedLinks = new Set(
  data.conflicts
    .filter((c) => c.rule_id === "SEQ-01" || c.rule_id === "SEQ-04")
    .flatMap((c) => c.activity_ids.flatMap((a) => c.activity_ids.map((b) => `${a}>${b}`))),
);

function startDay(a: Activity) {
  return dayNumber(a.start ?? data.project.start);
}
function finishDay(a: Activity) {
  return dayNumber(a.finish ?? a.start ?? data.project.start);
}

export function ScheduleView({ initialActivity }: { initialActivity?: string }) {
  const [zoom, setZoom] = useState<Zoom>("month");
  const [groupBy, setGroupBy] = useState<GroupBy>("party");
  const [query, setQuery] = useState("");
  const [criticalOnly, setCriticalOnly] = useState(false);
  const [issuesOnly, setIssuesOnly] = useState(false);
  const [allLinks, setAllLinks] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(
    initialActivity && activityById.has(initialActivity) ? initialActivity : null,
  );
  const [trace, setTrace] = useState<Conflict | null>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const ppd = PX_PER_DAY[zoom];
  const origin = useMemo(() => {
    const first = fromDayNumber(dayNumber(data.project.start) - 10);
    return Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), 1) / 86_400_000;
  }, []);
  const end = useMemo(() => {
    const lates = data.activities.map((a) => (a.late_finish ? dayNumber(a.late_finish) : 0));
    return Math.max(dayNumber(data.project.finish), ...lates) + 30;
  }, []);
  const timelineW = (end - origin) * ppd;
  const x = (day: number) => (day - origin) * ppd;

  const rows = useMemo<Row[]>(() => {
    const needle = query.trim().toLowerCase();
    const visible = data.activities
      .filter((a) => !criticalOnly || a.critical)
      .filter((a) => !issuesOnly || conflictsByActivity.has(a.id))
      .filter(
        (a) =>
          !needle ||
          a.id.toLowerCase().includes(needle) ||
          a.name.toLowerCase().includes(needle) ||
          a.party.toLowerCase().includes(needle),
      )
      .sort((a, b) => startDay(a) - startDay(b) || a.id.localeCompare(b.id));
    if (groupBy === "none") return visible.map((activity) => ({ kind: "activity", activity }));

    const groups = new Map<string, Activity[]>();
    for (const activity of visible) {
      const key = groupBy === "party" ? activity.party : activity.discipline;
      groups.set(key, [...(groups.get(key) ?? []), activity]);
    }
    const ordered = [...groups.entries()].sort(
      ([, a], [, b]) => startDay(a[0]) - startDay(b[0]),
    );
    return ordered.flatMap(([key, activities]): Row[] => [
      { kind: "group", key, label: groupBy === "party" ? key : key.replaceAll("_", " "), activities },
      ...(collapsed.has(key)
        ? []
        : activities.map((activity): Row => ({ kind: "activity", activity }))),
    ]);
  }, [query, criticalOnly, issuesOnly, groupBy, collapsed]);

  const rowIndex = useMemo(() => {
    const map = new Map<string, number>();
    rows.forEach((row, index) => {
      if (row.kind === "activity") map.set(row.activity.id, index);
    });
    return map;
  }, [rows]);

  const traced = useMemo(
    () => (trace ? new Set([...trace.activity_ids, ...trace.downstream_ids]) : null),
    [trace],
  );

  // Bring an activity opened from another page into view once.
  useEffect(() => {
    if (!initialActivity || !scroller.current) return;
    const index = rowIndex.get(initialActivity);
    const activity = activityById.get(initialActivity);
    if (index === undefined || !activity) return;
    scroller.current.scrollTo({
      top: Math.max(0, index * ROW_H - 120),
      left: Math.max(0, x(startDay(activity)) - 240),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const links = data.dependencies.filter(
    (d) =>
      rowIndex.has(d.predecessor) &&
      rowIndex.has(d.successor) &&
      (allLinks || d.predecessor === selected || d.successor === selected),
  );

  const months: number[] = [];
  for (let day = origin; day < end; ) {
    months.push(day);
    const date = fromDayNumber(day);
    day = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1) / 86_400_000;
  }
  const weeks: number[] = [];
  const firstMonday = origin + ((8 - fromDayNumber(origin).getUTCDay()) % 7);
  for (let day = firstMonday; day < end; day += 7) weeks.push(day);

  const selectedActivity = selected ? activityById.get(selected) : undefined;

  return (
    <div className="flex h-[calc(100vh-53px)] flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-5 py-3">
        <div className="relative">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search activities, IDs, parties"
            className="w-64 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm outline-none focus:border-indigo-400 focus:bg-white"
          />
        </div>
        <Segmented
          value={groupBy}
          onChange={setGroupBy}
          options={[
            { value: "party", label: "By party" },
            { value: "discipline", label: "By discipline" },
            { value: "none", label: "Flat" },
          ]}
        />
        <Segmented
          value={zoom}
          onChange={setZoom}
          options={[
            { value: "week", label: "Weeks" },
            { value: "month", label: "Months" },
            { value: "quarter", label: "Quarters" },
          ]}
        />
        <Toggle checked={criticalOnly} onChange={setCriticalOnly} label="Critical path" />
        <Toggle checked={issuesOnly} onChange={setIssuesOnly} label="With issues" />
        <Toggle checked={allLinks} onChange={setAllLinks} label="All links" />
        <Legend />
      </div>

      {trace && (
        <div className="flex items-center gap-3 border-b border-amber-200 bg-amber-50 px-5 py-2 text-sm text-amber-900">
          <span className="font-medium">Tracing {trace.rule_id}:</span>
          <span className="truncate">{trace.title}</span>
          <span className="shrink-0 text-amber-700">
            {trace.activity_ids.length} directly affected, {trace.downstream_ids.length} downstream
          </span>
          <button
            onClick={() => setTrace(null)}
            className="ml-auto shrink-0 rounded-md bg-white px-2 py-0.5 text-xs font-medium ring-1 ring-amber-300"
          >
            Clear
          </button>
        </div>
      )}

      <div ref={scroller} className="relative min-h-0 flex-1 overflow-auto bg-white">
        <div className="relative" style={{ width: TABLE_W + timelineW }}>
          {/* Header */}
          <div className="sticky top-0 z-30 flex border-b border-slate-200" style={{ height: HEADER_H }}>
            <div
              className="sticky left-0 z-40 flex items-end border-r border-slate-200 bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-500 uppercase"
              style={{ width: TABLE_W }}
            >
              {COLUMNS.map((column) => (
                <div
                  key={column.key}
                  className={cx("px-2 pb-2", column.key !== "id" && column.key !== "name" && "text-right")}
                  style={{ width: column.width }}
                >
                  {column.label}
                </div>
              ))}
            </div>
            <div className="relative bg-slate-50" style={{ width: timelineW }}>
              {months.map((day) => (
                <div
                  key={day}
                  className="absolute top-0 h-1/2 truncate border-l border-slate-200 px-1.5 pt-1 text-xs font-medium text-slate-600"
                  style={{ left: x(day), width: 31 * ppd }}
                >
                  {zoom === "quarter" ? monthLabel(day).replace(/ 20(\d\d)/, " ’$1") : monthLabel(day)}
                </div>
              ))}
              {zoom !== "quarter" &&
                weeks.map((day) => (
                  <div
                    key={day}
                    className="absolute bottom-0 h-1/2 border-l border-slate-200/70 pt-1 pl-1 text-[10px] text-slate-400"
                    style={{ left: x(day) }}
                  >
                    {ppd * 7 >= 28 ? fromDayNumber(day).getUTCDate() : ""}
                  </div>
                ))}
              <div
                className="absolute bottom-0 z-10 -translate-x-1/2 rounded-t bg-indigo-600 px-1.5 text-[10px] font-medium text-white"
                style={{ left: x(DATA_DATE) }}
              >
                Data date
              </div>
            </div>
          </div>

          {/* Body */}
          <div className="relative" style={{ height: rows.length * ROW_H }}>
            <svg
              className="pointer-events-none absolute top-0"
              style={{ left: TABLE_W, width: timelineW, height: rows.length * ROW_H }}
            >
              {months.map((day) => (
                <line key={day} x1={x(day)} x2={x(day)} y1={0} y2="100%" stroke="#e2e8f0" />
              ))}
              <line
                x1={x(DATA_DATE)}
                x2={x(DATA_DATE)}
                y1={0}
                y2="100%"
                stroke="#4f46e5"
                strokeWidth={1.5}
                strokeDasharray="4 3"
              />
            </svg>

            {rows.map((row, index) =>
              row.kind === "group" ? (
                <GroupRow
                  key={`g-${row.key}`}
                  row={row}
                  top={index * ROW_H}
                  collapsed={collapsed.has(row.key)}
                  onToggle={() =>
                    setCollapsed((current) => {
                      const next = new Set(current);
                      if (next.has(row.key)) next.delete(row.key);
                      else next.add(row.key);
                      return next;
                    })
                  }
                  x={x}
                  timelineW={timelineW}
                />
              ) : (
                <ActivityRow
                  key={row.activity.id}
                  activity={row.activity}
                  top={index * ROW_H}
                  selected={selected === row.activity.id}
                  dimmed={traced !== null && !traced.has(row.activity.id)}
                  tracedRoot={trace?.activity_ids.includes(row.activity.id) ?? false}
                  onSelect={() => setSelected(row.activity.id)}
                  x={x}
                  timelineW={timelineW}
                />
              ),
            )}

            <svg
              className="pointer-events-none absolute top-0 z-10"
              style={{ left: TABLE_W, width: timelineW, height: rows.length * ROW_H }}
            >
              <defs>
                {["#6366f1", "#f43f5e", "#94a3b8"].map((color) => (
                  <marker
                    key={color}
                    id={`arrow-${color.slice(1)}`}
                    viewBox="0 0 8 8"
                    refX="7"
                    refY="4"
                    markerWidth="7"
                    markerHeight="7"
                    orient="auto-start-reverse"
                  >
                    <path d="M0,0 L8,4 L0,8 z" fill={color} />
                  </marker>
                ))}
              </defs>
              {links.map((link) => (
                <LinkPath
                  key={`${link.predecessor}>${link.successor}`}
                  link={link}
                  rowIndex={rowIndex}
                  x={x}
                  emphasis={link.predecessor === selected || link.successor === selected}
                />
              ))}
            </svg>
          </div>
        </div>
      </div>

      {selectedActivity && (
        <DetailPane
          activity={selectedActivity}
          onClose={() => setSelected(null)}
          onSelect={setSelected}
          onTrace={(conflict) => setTrace(conflict)}
        />
      )}
    </div>
  );
}

function Legend() {
  const item = (swatch: string, label: string) => (
    <span className="inline-flex items-center gap-1.5">
      <span className={swatch} />
      {label}
    </span>
  );
  return (
    <div className="ml-auto flex flex-wrap items-center gap-3 text-xs text-slate-500">
      {item("h-2 w-4 rounded-sm bg-indigo-500", "Planned")}
      {item("h-2 w-4 rounded-sm bg-rose-500", "Critical")}
      {item("h-2 w-4 rounded-sm bg-slate-300", "Complete")}
      {item("h-0.5 w-4 bg-slate-400", "Float")}
      {item("h-2 w-2 rotate-45 bg-slate-800", "Milestone")}
      {item("h-2 w-2 rounded-full bg-amber-400 ring-2 ring-amber-100", "Has issues")}
    </div>
  );
}

function GroupRow({
  row,
  top,
  collapsed,
  onToggle,
  x,
  timelineW,
}: {
  row: Extract<Row, { kind: "group" }>;
  top: number;
  collapsed: boolean;
  onToggle: () => void;
  x: (day: number) => number;
  timelineW: number;
}) {
  const start = Math.min(...row.activities.map(startDay));
  const finish = Math.max(...row.activities.map(finishDay));
  const issues = new Set(row.activities.flatMap((a) => conflictsByActivity.get(a.id) ?? [])).size;
  return (
    <div className="absolute left-0 flex" style={{ top, height: ROW_H }}>
      <button
        onClick={onToggle}
        className="sticky left-0 z-20 flex items-center gap-2 border-r border-b border-slate-200 bg-slate-100 px-2 text-left text-xs font-semibold text-slate-700"
        style={{ width: TABLE_W }}
      >
        <svg viewBox="0 0 20 20" className={cx("h-3.5 w-3.5 transition", !collapsed && "rotate-90")}>
          <path d="M7 5l6 5-6 5" fill="none" stroke="currentColor" strokeWidth={2} />
        </svg>
        <span className="truncate capitalize">{row.label}</span>
        <span className="font-normal text-slate-400">{row.activities.length}</span>
        {issues > 0 && (
          <span className="ml-auto rounded-full bg-amber-100 px-1.5 text-[10px] font-medium text-amber-800">
            {issues} {issues === 1 ? "issue" : "issues"}
          </span>
        )}
      </button>
      <div className="relative border-b border-slate-200 bg-slate-100/60" style={{ width: timelineW }}>
        <div
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-sm bg-slate-700"
          style={{ left: x(start), width: Math.max((finish - start) * (x(1) - x(0)), 2) }}
        />
      </div>
    </div>
  );
}

function ActivityRow({
  activity,
  top,
  selected,
  dimmed,
  tracedRoot,
  onSelect,
  x,
  timelineW,
}: {
  activity: Activity;
  top: number;
  selected: boolean;
  dimmed: boolean;
  tracedRoot: boolean;
  onSelect: () => void;
  x: (day: number) => number;
  timelineW: number;
}) {
  const issues = conflictsByActivity.get(activity.id) ?? [];
  const start = startDay(activity);
  const finish = finishDay(activity);
  const barColor =
    activity.status === "complete"
      ? "bg-slate-300"
      : activity.critical
        ? "bg-rose-500"
        : activity.status === "in_progress"
          ? "bg-sky-500"
          : "bg-indigo-500";
  const float = activity.total_float;
  const lateFinish = activity.late_finish ? dayNumber(activity.late_finish) : null;

  return (
    <div
      className={cx(
        "group absolute left-0 flex cursor-pointer transition-opacity",
        dimmed && "opacity-30",
      )}
      style={{ top, height: ROW_H }}
      onClick={onSelect}
    >
      <div
        className={cx(
          "sticky left-0 z-20 flex items-center border-r border-b border-slate-100 text-xs",
          selected ? "bg-indigo-50" : "bg-white group-hover:bg-slate-50",
        )}
        style={{ width: TABLE_W }}
      >
        <div className="truncate px-2 font-mono text-[11px] text-slate-500" style={{ width: 64 }}>
          {activity.id}
        </div>
        <div className="flex min-w-0 items-center gap-1.5 px-2" style={{ width: 216 }}>
          {issues.length > 0 && (
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400 ring-2 ring-amber-100" />
          )}
          <span className={cx("truncate", activity.status === "complete" ? "text-slate-400" : "text-slate-800")}>
            {activity.name}
          </span>
        </div>
        <div className="px-2 text-right whitespace-nowrap tabular-nums text-slate-600" style={{ width: 82 }}>
          {fmtDate(activity.start)}
        </div>
        <div className="px-2 text-right whitespace-nowrap tabular-nums text-slate-600" style={{ width: 82 }}>
          {fmtDate(activity.finish)}
        </div>
        <div className="px-2 text-right tabular-nums text-slate-500" style={{ width: 42 }}>
          {activity.duration ?? "—"}
        </div>
        <div
          className={cx(
            "px-2 text-right tabular-nums",
            float === null ? "text-slate-300" : float < 0 ? "font-semibold text-rose-600" : float === 0 ? "text-rose-500" : "text-slate-500",
          )}
          style={{ width: 48 }}
        >
          {float ?? "—"}
        </div>
      </div>

      <div
        className={cx("relative border-b border-slate-100", selected && "bg-indigo-50/50")}
        style={{ width: timelineW }}
      >
        {float !== null && float > 0 && lateFinish !== null && (
          <div
            className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-slate-300"
            style={{ left: x(finish), width: x(lateFinish) - x(finish) }}
          />
        )}
        {activity.milestone || finish === start ? (
          <div
            className={cx(
              "absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rotate-45",
              activity.critical ? "bg-rose-600" : "bg-slate-800",
              tracedRoot && "ring-2 ring-amber-400",
            )}
            style={{ left: x(start) }}
            title={`${activity.name}: ${fmtDate(activity.start)}`}
          />
        ) : (
          <div
            className={cx(
              "absolute top-1/2 h-3.5 -translate-y-1/2 rounded-[3px] shadow-sm",
              barColor,
              selected && "ring-2 ring-indigo-300 ring-offset-1",
              tracedRoot && "ring-2 ring-amber-400 ring-offset-1",
            )}
            style={{ left: x(start), width: Math.max(x(finish) - x(start), 3) }}
            title={`${activity.name}: ${fmtDate(activity.start)} – ${fmtDate(activity.finish)}`}
          />
        )}
        <div
          className="pointer-events-none absolute top-1/2 -translate-y-1/2 truncate text-[11px] whitespace-nowrap text-slate-500"
          style={{ left: x(Math.max(finish, lateFinish ?? finish)) + 8 }}
        >
          {activity.name}
          {issues.length > 0 && <span className="ml-1.5 font-medium text-amber-600">⚠ {issues.length}</span>}
        </div>
      </div>
    </div>
  );
}

function LinkPath({
  link,
  rowIndex,
  x,
  emphasis,
}: {
  link: Dependency;
  rowIndex: Map<string, number>;
  x: (day: number) => number;
  emphasis: boolean;
}) {
  const predecessor = activityById.get(link.predecessor)!;
  const successor = activityById.get(link.successor)!;
  const fromFinish = link.type === "FS" || link.type === "FF";
  const toStart = link.type === "FS" || link.type === "SS";
  const x1 = x(fromFinish ? finishDay(predecessor) : startDay(predecessor));
  const x2 = x(toStart ? startDay(successor) : finishDay(successor));
  const y1 = rowIndex.get(link.predecessor)! * ROW_H + ROW_H / 2;
  const y2 = rowIndex.get(link.successor)! * ROW_H + ROW_H / 2;
  const broken = violatedLinks.has(`${link.predecessor}>${link.successor}`);
  const color = broken ? "#f43f5e" : emphasis ? "#6366f1" : "#94a3b8";
  const elbow = fromFinish ? x1 + 6 : x1 - 6;
  return (
    <path
      d={`M${x1},${y1} H${elbow} V${y2} H${x2}`}
      fill="none"
      stroke={color}
      strokeWidth={emphasis || broken ? 1.5 : 1}
      strokeOpacity={emphasis || broken ? 1 : 0.6}
      strokeDasharray={broken ? "4 2" : undefined}
      markerEnd={`url(#arrow-${color.slice(1)})`}
    />
  );
}

type Tab = "general" | "relationships" | "linked" | "issues";

function DetailPane({
  activity,
  onClose,
  onSelect,
  onTrace,
}: {
  activity: Activity;
  onClose: () => void;
  onSelect: (id: string) => void;
  onTrace: (conflict: Conflict) => void;
}) {
  const [tab, setTab] = useState<Tab>("general");
  const issues = conflictsByActivity.get(activity.id) ?? [];
  const predecessors = data.dependencies.filter((d) => d.successor === activity.id);
  const successors = data.dependencies.filter((d) => d.predecessor === activity.id);
  const gates = data.gates.filter((g) => g.gated === activity.id);
  const submittals = data.submittals.filter((s) => s.activities.includes(activity.id));
  const items = data.procurement.filter(
    (p) => p.install_activity === activity.id || p.inspection_activity === activity.id,
  );

  const tabs: { value: Tab; label: string }[] = [
    { value: "general", label: "General" },
    { value: "relationships", label: `Relationships (${predecessors.length + successors.length})` },
    { value: "linked", label: `Submittals & procurement (${submittals.length + items.length})` },
    { value: "issues", label: `Issues (${issues.length})` },
  ];

  return (
    <div className="h-72 shrink-0 border-t border-slate-200 bg-white shadow-[0_-4px_12px_-6px_rgba(15,23,42,0.15)]">
      <div className="flex items-center gap-4 border-b border-slate-100 px-5">
        <div className="py-2.5">
          <span className="font-mono text-xs text-slate-400">{activity.id}</span>
          <span className="ml-2 text-sm font-semibold text-slate-800">{activity.name}</span>
        </div>
        <div className="flex gap-1">
          {tabs.map((t) => (
            <button
              key={t.value}
              onClick={() => setTab(t.value)}
              className={cx(
                "border-b-2 px-3 py-2.5 text-xs font-medium",
                tab === t.value
                  ? "border-indigo-600 text-indigo-700"
                  : "border-transparent text-slate-500 hover:text-slate-800",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        <button onClick={onClose} className="ml-auto text-slate-400 hover:text-slate-700" aria-label="Close">
          ✕
        </button>
      </div>

      <div className="h-[calc(100%-45px)] overflow-auto px-5 py-4 text-sm">
        {tab === "general" && (
          <dl className="grid grid-cols-2 gap-x-8 gap-y-3 md:grid-cols-4">
            <Field label="Responsible party" value={activity.party} />
            <Field label="Discipline" value={activity.discipline.replaceAll("_", " ")} />
            <Field label="Activity type" value={activity.type} />
            <Field label="Status" value={<StatusPill status={activity.status} />} />
            <Field label="Planned start" value={fmtDate(activity.planned_start)} />
            <Field label="Planned finish" value={fmtDate(activity.planned_finish)} />
            <Field label="Actual start" value={fmtDate(activity.actual_start)} />
            <Field label="Actual finish" value={fmtDate(activity.actual_finish)} />
            <Field label="Duration" value={activity.duration === null ? "—" : `${activity.duration} days`} />
            <Field
              label="Total float"
              value={
                activity.total_float === null ? (
                  "—"
                ) : (
                  <span className={cx(activity.total_float <= 0 && "font-semibold text-rose-600")}>
                    {activity.total_float} days
                  </span>
                )
              }
            />
            <Field label="Late finish" value={fmtDate(activity.late_finish)} />
            <Field label="On critical path" value={activity.critical ? "Yes" : "No"} />
          </dl>
        )}

        {tab === "relationships" && (
          <div className="grid gap-6 md:grid-cols-2">
            <LinkTable title="Predecessors" links={predecessors} other={(d) => d.predecessor} onSelect={onSelect} />
            <LinkTable title="Successors" links={successors} other={(d) => d.successor} onSelect={onSelect} />
            {gates.length > 0 && (
              <div className="md:col-span-2">
                <div className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
                  Inspection and approval gates
                </div>
                {gates.map((g) => (
                  <button key={g.gate} onClick={() => onSelect(g.gate)} className="mr-2 text-indigo-600 hover:underline">
                    Waits for {g.gate} {activityById.get(g.gate)?.name}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "linked" && (
          <div className="space-y-4">
            {submittals.length + items.length === 0 && <Empty text="No submittals or long-lead items are linked." />}
            {submittals.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center gap-3">
                <span className="font-mono text-xs text-slate-400">{s.id}</span>
                <span className="font-medium text-slate-800">{s.name}</span>
                <StatusPill status={s.status} />
                <span className="text-slate-500">
                  Required {fmtDate(s.required)} · Approved {fmtDate(s.approved)}
                </span>
                <Link href="/submittals" className="text-xs text-indigo-600 hover:underline">
                  Open register
                </Link>
              </div>
            ))}
            {items.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center gap-3">
                <span className="font-mono text-xs text-slate-400">{p.id}</span>
                <span className="font-medium text-slate-800">{p.name}</span>
                <span className="text-slate-500">
                  {p.lead_time_days}-day lead · delivery {fmtDate(p.delivery)} · needed {fmtDate(p.required_on_site)}
                </span>
                <Link href="/procurement" className="text-xs text-indigo-600 hover:underline">
                  Open log
                </Link>
              </div>
            ))}
          </div>
        )}

        {tab === "issues" && (
          <div className="space-y-3">
            {issues.length === 0 && <Empty text="No issues touch this activity." />}
            {issues.map((issue) => (
              <div key={issue.id} className="rounded-lg border border-slate-200 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityPill severity={issue.severity} />
                  <span className="font-mono text-xs text-slate-400">{issue.rule_id}</span>
                  <span className="font-medium text-slate-800">{issue.title}</span>
                </div>
                {issue.blocking_action && <p className="mt-1.5 text-slate-600">{issue.blocking_action}</p>}
                <div className="mt-2 flex gap-3 text-xs">
                  <button onClick={() => onTrace(issue)} className="font-medium text-amber-700 hover:underline">
                    Trace impact ({issue.downstream_ids.length} downstream)
                  </button>
                  <Link
                    href={issue.type === "shop_drawing" ? `/drawings?issue=${issue.id}` : `/issues?issue=${issue.id}`}
                    className="font-medium text-indigo-600 hover:underline"
                  >
                    {issue.type === "shop_drawing" ? "Open in drawing review" : "Open issue"}
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Field({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-slate-400">{label}</dt>
      <dd className="mt-0.5 text-slate-800">{value}</dd>
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="text-slate-400">{text}</p>;
}

function LinkTable({
  title,
  links,
  other,
  onSelect,
}: {
  title: string;
  links: Dependency[];
  other: (d: Dependency) => string;
  onSelect: (id: string) => void;
}) {
  return (
    <div>
      <div className="mb-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">{title}</div>
      {links.length === 0 ? (
        <Empty text="None" />
      ) : (
        <table className="w-full text-left text-xs">
          <thead className="text-slate-400">
            <tr>
              <th className="py-1 font-medium">ID</th>
              <th className="py-1 font-medium">Activity</th>
              <th className="py-1 font-medium">Type</th>
              <th className="py-1 text-right font-medium">Lag</th>
              <th className="py-1 text-right font-medium">Float</th>
            </tr>
          </thead>
          <tbody>
            {links.map((link) => {
              const activity = activityById.get(other(link));
              const broken = violatedLinks.has(`${link.predecessor}>${link.successor}`);
              return (
                <tr
                  key={`${link.predecessor}>${link.successor}`}
                  onClick={() => onSelect(other(link))}
                  className="cursor-pointer border-t border-slate-100 hover:bg-slate-50"
                >
                  <td className="py-1.5 font-mono text-slate-500">{other(link)}</td>
                  <td className="py-1.5 text-slate-800">
                    {activity?.name}
                    {broken && <span className="ml-2 rounded bg-rose-50 px-1 text-[10px] text-rose-600">logic broken</span>}
                  </td>
                  <td className="py-1.5">{link.type}</td>
                  <td className="py-1.5 text-right tabular-nums">{link.lag}d</td>
                  <td className="py-1.5 text-right tabular-nums">{activity?.total_float ?? "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}

