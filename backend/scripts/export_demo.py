#!/usr/bin/env python3
"""Export the sample project, run through the real engine, as data for the demo frontend.

Run from backend/: python scripts/export_demo.py

Writes frontend/src/data/demo.json and a PNG of every drawing sheet to frontend/public/demo/.
Every conflict, float value and drawing location in the output comes from the same parsers,
checkers and impact analysis the evaluation runs. The frontend only displays it. This stands in
for the API until the upload endpoints and the analysis job exist.
"""

import json
import sys
from datetime import date
from pathlib import Path

import pypdfium2 as pdfium

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "eval"))

from run_eval import EXPECTED_PATH, SAMPLE_DATA_DIR, load_drawings, load_files  # noqa: E402

from app.checkers.registry import run_checkers  # noqa: E402
from app.checkers.severity import classify_severity  # noqa: E402
from app.domain.records import ProjectSnapshot  # noqa: E402
from app.impact.network import downstream_activities, total_float  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402

FRONTEND_DIR = BACKEND_DIR.parent / "frontend"
DATA_PATH = FRONTEND_DIR / "src" / "data" / "demo.json"
SHEETS_DIR = FRONTEND_DIR / "public" / "demo" / "sheets"
RENDER_SCALE = 1.5

RULES = {
    "SEQ-01": "Relationship type and lag between two activities not respected",
    "SEQ-02": "Activity starts before its linked submittal is approved",
    "SEQ-03": "Work starts before the inspection or approval gate it depends on",
    "SEQ-04": "Activities form a circular dependency",
    "PROC-01": "Order date plus lead time is later than the required on-site date",
    "PROC-02": "Submittal approved after the latest date the item can be ordered",
    "PROC-03": "Expected delivery is later than the install activity's start",
    "STL-01": "Shop drawing details a different steel section than the design",
    "STL-02": "Design member missing from the shop drawings",
    "STL-03": "Shop drawing member not on the design drawings",
    "STL-04": "Top of steel differs from the design",
    "STL-05": "Camber differs from the design",
}


def iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def related_activities(snapshot: ProjectSnapshot, sources) -> set[str]:
    """Activities a conflict touches, directly or through its submittal or procurement item."""
    submittals = {s.external_id: s for s in snapshot.submittals}
    items = {p.external_id: p for p in snapshot.procurement}
    found: set[str] = set()
    for source in sources:
        if source.kind == "activity":
            found.add(source.external_id)
        elif source.kind == "submittal" and source.external_id in submittals:
            found.update(submittals[source.external_id].linked_activity_ids)
        elif source.kind == "procurement_item" and source.external_id in items:
            item = items[source.external_id]
            found.update(a for a in (item.install_activity_id, item.inspection_activity_id) if a)
    return found


def render_sheets(snapshot: ProjectSnapshot) -> list[dict]:
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    sheets = []
    for sheet in snapshot.drawing_sheets:
        document = pdfium.PdfDocument(SAMPLE_DATA_DIR / "documents" / sheet.document)
        page = document[sheet.page - 1]
        width, height = page.get_size()
        image = page.render(scale=RENDER_SCALE).to_pil().convert("L")
        image.save(SHEETS_DIR / f"{sheet.sheet}.png", optimize=True)
        document.close()
        sheets.append(
            {
                "sheet": sheet.sheet,
                "document": sheet.document,
                "page": sheet.page,
                "role": sheet.role.value,
                "level": sheet.level,
                "submittal_id": sheet.submittal_id,
                "member_count": sheet.member_count,
                "image": f"/demo/sheets/{sheet.sheet}.png",
                "width": width,
                "height": height,
            }
        )
    return sheets


def main() -> None:
    bundle = build_snapshot(load_files("csv"), load_drawings())
    if not bundle.ok:
        raise SystemExit("\n".join(str(error) for error in bundle.errors))
    snapshot = bundle.snapshot
    snapshot.data_date = date.fromisoformat(json.loads(EXPECTED_PATH.read_text())["data_date"])
    result = run_checkers(snapshot)
    floats = total_float(snapshot)

    activities = []
    for activity in snapshot.activities:
        float_result = floats.get(activity.external_id)
        start, finish = activity.effective_start, activity.effective_finish
        activities.append(
            {
                "id": activity.external_id,
                "name": activity.name,
                "party": activity.party,
                "discipline": activity.discipline.value,
                "type": activity.activity_type.value,
                "status": activity.status.value,
                "milestone": activity.is_milestone or activity.activity_type.value == "milestone",
                "start": iso(start),
                "finish": iso(finish),
                "planned_start": iso(activity.planned_start),
                "planned_finish": iso(activity.planned_finish),
                "actual_start": iso(activity.actual_start),
                "actual_finish": iso(activity.actual_finish),
                "duration": (finish - start).days if start and finish else None,
                "total_float": float_result.total_float_days if float_result else None,
                "late_finish": iso(float_result.late_finish) if float_result else None,
                "critical": bool(float_result and float_result.critical),
            }
        )

    conflicts = []
    for conflict in result.conflicts:
        touched = related_activities(snapshot, conflict.sources)
        conflicts.append(
            {
                "id": conflict.fingerprint[:12],
                "rule_id": conflict.rule_id,
                "rule": RULES.get(conflict.rule_id, conflict.rule_id),
                "type": conflict.type.value,
                "severity": classify_severity(
                    conflict.rule_id, conflict.slip_days, facts=conflict.facts
                ).value,
                "title": conflict.title,
                "facts": conflict.facts,
                "sources": [source.to_dict() for source in conflict.sources],
                "slip_days": conflict.slip_days,
                "latest_feasible_date": iso(conflict.latest_feasible_date),
                "blocking_action": conflict.blocking_action,
                "parties": list(conflict.parties),
                "activity_ids": sorted(touched),
                "downstream_ids": downstream_activities(snapshot, touched),
            }
        )

    starts = [a.effective_start for a in snapshot.activities if a.effective_start]
    finishes = [a.effective_finish for a in snapshot.activities if a.effective_finish]
    data = {
        "project": {
            "name": "Cedar Point Office Building",
            "note": "Fictional sample project",
            "data_date": iso(snapshot.data_date),
            "start": iso(min(starts)),
            "finish": iso(max(finishes)),
        },
        "rules": RULES,
        "activities": activities,
        "dependencies": [
            {
                "predecessor": d.predecessor_id,
                "successor": d.successor_id,
                "type": d.type.value,
                "lag": d.lag_days,
            }
            for d in snapshot.dependencies
        ],
        "gates": [
            {"gated": g.gated_activity_id, "gate": g.gate_activity_id} for g in snapshot.gates
        ],
        "submittals": [
            {
                "id": s.external_id,
                "name": s.name,
                "party": s.party,
                "discipline": s.discipline.value,
                "submitted": iso(s.submitted_date),
                "required": iso(s.required_approval_date),
                "approved": iso(s.approved_date),
                "status": s.status.value,
                "activities": list(s.linked_activity_ids),
            }
            for s in snapshot.submittals
        ],
        "procurement": [
            {
                "id": p.external_id,
                "name": p.name,
                "party": p.party,
                "submittal": p.linked_submittal_id,
                "lead_time_days": p.lead_time_days,
                "ordered": iso(p.order_date),
                "delivery": iso(p.expected_delivery),
                "required_on_site": iso(p.required_on_site_date),
                "install_activity": p.install_activity_id,
                "inspection_activity": p.inspection_activity_id,
            }
            for p in snapshot.procurement
        ],
        "sheets": render_sheets(snapshot),
        "conflicts": conflicts,
        "skipped": [
            {"rule_id": s.rule_id, "item_id": s.item_id, "reason": s.reason} for s in result.skipped
        ],
        "warnings": [str(warning) for warning in bundle.warnings],
    }
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATA_PATH.write_text(json.dumps(data, indent=1) + "\n")
    print(f"{len(activities)} activities, {len(conflicts)} conflicts, {len(data['sheets'])} sheets")
    print(
        f"Wrote {DATA_PATH.relative_to(BACKEND_DIR.parent)} and {len(data['sheets'])} sheet images"
    )


if __name__ == "__main__":
    main()
