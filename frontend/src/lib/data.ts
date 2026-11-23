import raw from "@/data/project.json";

import type { Activity, Conflict, DemoData, Severity, Sheet } from "./types";

// Produced by backend/scripts/export_demo.py from the real parsers and checkers: the sample
// project, or a real one exported with --project. Nothing on screen is computed here beyond
// sorting, grouping, and placing bars on a timeline.
export const data = raw as unknown as DemoData;

export const activityById = new Map<string, Activity>(data.activities.map((a) => [a.id, a]));
export const sheetByName = new Map<string, Sheet>(data.sheets.map((s) => [s.sheet, s]));

export const SEVERITY_ORDER: Severity[] = ["critical", "high", "medium", "low"];

export function bySeverity(a: Conflict, b: Conflict): number {
  return (
    SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity) ||
    (b.slip_days ?? 0) - (a.slip_days ?? 0) ||
    a.rule_id.localeCompare(b.rule_id)
  );
}

export const conflictsByActivity = (() => {
  const map = new Map<string, Conflict[]>();
  for (const conflict of data.conflicts) {
    for (const id of conflict.activity_ids) {
      map.set(id, [...(map.get(id) ?? []), conflict]);
    }
  }
  return map;
})();

export const CATEGORY_LABEL: Record<Conflict["type"], string> = {
  sequence: "Schedule logic",
  procurement: "Procurement",
  shop_drawing: "Shop drawings",
};

// Dates arrive as YYYY-MM-DD. Work in whole UTC days so nothing shifts with the viewer's zone.
const DAY = 86_400_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function dayNumber(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, m - 1, d) / DAY;
}

export function fromDayNumber(day: number): Date {
  return new Date(day * DAY);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = fromDayNumber(dayNumber(iso));
  const dd = String(date.getUTCDate()).padStart(2, "0");
  return `${dd} ${MONTHS[date.getUTCMonth()]} ${String(date.getUTCFullYear()).slice(2)}`;
}

export function fmtLongDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = fromDayNumber(dayNumber(iso));
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}, ${date.getUTCFullYear()}`;
}

export function monthLabel(day: number): string {
  const date = fromDayNumber(day);
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}

export const DATA_DATE = dayNumber(data.project.data_date);

export function shortParty(party: string): string {
  return party.replace(/\s*\(Owner\)$/, "").replace(/ (General Contractors|Consultants)$/, "");
}

export function sheetOf(source: { external_id: string }): Sheet | undefined {
  return sheetByName.get(source.external_id.split(":")[0]);
}
