export type Severity = "critical" | "high" | "medium" | "low";

export interface Activity {
  id: string;
  name: string;
  party: string;
  discipline: string;
  type: string;
  status: "not_started" | "in_progress" | "complete";
  milestone: boolean;
  start: string | null;
  finish: string | null;
  planned_start: string | null;
  planned_finish: string | null;
  actual_start: string | null;
  actual_finish: string | null;
  duration: number | null;
  total_float: number | null;
  late_finish: string | null;
  critical: boolean;
}

export interface Dependency {
  predecessor: string;
  successor: string;
  type: "FS" | "SS" | "FF" | "SF";
  lag: number;
}

export interface Submittal {
  id: string;
  name: string;
  party: string;
  discipline: string;
  submitted: string | null;
  required: string | null;
  approved: string | null;
  status: string;
  activities: string[];
}

export interface ProcurementItem {
  id: string;
  name: string;
  party: string;
  submittal: string | null;
  lead_time_days: number;
  ordered: string | null;
  delivery: string | null;
  required_on_site: string | null;
  install_activity: string | null;
  inspection_activity: string | null;
}

export type BBox = [number, number, number, number];

export interface Source {
  kind: string;
  external_id: string;
  source_ref: string;
  name: string;
  document?: string;
  page?: number;
  bbox?: BBox;
}

export interface Conflict {
  id: string;
  rule_id: string;
  rule: string;
  type: "sequence" | "procurement" | "shop_drawing";
  severity: Severity;
  title: string;
  facts: Record<string, string | number | boolean | null>;
  sources: Source[];
  slip_days: number | null;
  latest_feasible_date: string | null;
  blocking_action: string | null;
  parties: string[];
  activity_ids: string[];
  downstream_ids: string[];
}

export interface Sheet {
  sheet: string;
  document: string;
  page: number;
  role: "design" | "shop";
  level: string | null;
  submittal_id: string | null;
  member_count: number;
  image: string;
  width: number;
  height: number;
}

export interface DemoData {
  project: { name: string; note: string; data_date: string; start: string; finish: string };
  rules: Record<string, string>;
  activities: Activity[];
  dependencies: Dependency[];
  gates: { gated: string; gate: string }[];
  submittals: Submittal[];
  procurement: ProcurementItem[];
  sheets: Sheet[];
  conflicts: Conflict[];
  skipped: { rule_id: string; item_id: string; reason: string }[];
  warnings: string[];
  errors?: string[];
}
