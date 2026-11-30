#!/usr/bin/env python3
"""Run a project through the real engine and export it as data for the demo frontend.

Run from backend/:

    python scripts/export_demo.py                       # the fictional sample project
    python scripts/export_demo.py --project ~/jobs/x    # a real project folder (see README)

Every conflict, float value and drawing location in the output comes from the same parsers,
checkers and impact analysis the evaluation runs. The frontend only displays it. This stands in
for the API until the upload endpoints and the analysis job exist.

The sample is written to frontend/src/data/sample.json and public/demo/, which are committed.
A real project is written only to frontend/src/data/project.json and public/local/, which git
ignores, so client drawings and schedules never end up in the repository. The app always shows
project.json; `npm run use-sample` in frontend/ switches back to the sample.
"""

import argparse
import json
import re
import shutil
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
from app.domain.enums import DrawingRole, FileKind  # noqa: E402
from app.domain.records import ProjectSnapshot  # noqa: E402
from app.impact.network import downstream_activities, total_float  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402
from app.parsers.drawings import DrawingFile  # noqa: E402

FRONTEND_DIR = BACKEND_DIR.parent / "frontend"
DATA_DIR = FRONTEND_DIR / "src" / "data"
SAMPLE_JSON = DATA_DIR / "sample.json"
PROJECT_JSON = DATA_DIR / "project.json"
SAMPLE_IMAGES = ("demo/sheets", FRONTEND_DIR / "public" / "demo" / "sheets")
LOCAL_IMAGES = ("local/sheets", FRONTEND_DIR / "public" / "local" / "sheets")
RENDER_SCALE = 1.5

CSV_FILES = {
    "activities.csv": FileKind.ACTIVITIES_CSV,
    "dependencies.csv": FileKind.DEPENDENCIES_CSV,
    "gates.csv": FileKind.GATES_CSV,
    "submittals.csv": FileKind.SUBMITTALS_CSV,
    "procurement.csv": FileKind.PROCUREMENT_CSV,
}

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
    "STL-06": "Shop drawing places a member somewhere other than the design",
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


def find_project_files(folder: Path) -> tuple[dict, list[DrawingFile], dict[str, Path]]:
    """Files by name: a .xer schedule or activities.csv and dependencies.csv, the other CSVs,
    and drawing PDFs under design/ and shop/ (or design_drawings/ and shop_drawings/). Anything
    missing is simply left out."""
    files = {}
    xer = sorted(folder.glob("*.xer"))
    if xer:
        files[FileKind.SCHEDULE_XER] = (xer[0].name, xer[0].read_bytes())
    for name, kind in CSV_FILES.items():
        if (folder / name).exists():
            files[kind] = (name, (folder / name).read_bytes())
    drawings, paths = [], {}
    for role in DrawingRole:
        pdfs = [
            *(folder / role.value).glob("*.pdf"),
            *(folder / f"{role.value}_drawings").glob("*.pdf"),
        ]
        for pdf in sorted(pdfs):
            drawings.append(DrawingFile(role, pdf.name, pdf.read_bytes()))
            paths[pdf.name] = pdf
    return files, drawings, paths


def render_sheets(snapshot: ProjectSnapshot, paths: dict[str, Path], images) -> list[dict]:
    url_prefix, folder = images
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    sheets = []
    for index, sheet in enumerate(snapshot.drawing_sheets):
        document = pdfium.PdfDocument(paths[sheet.document])
        page = document[sheet.page - 1]
        width, height = page.get_size()
        image = page.render(scale=RENDER_SCALE).to_pil().convert("L")
        filename = f"{index:02d}-{re.sub(r'[^A-Za-z0-9.-]+', '_', sheet.sheet)}.png"
        image.save(folder / filename, optimize=True)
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
                "image": f"/{url_prefix}/{filename}",
                "width": width,
                "height": height,
            }
        )
    return sheets


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--project", type=Path, help="folder holding a real project's files")
    parser.add_argument("--name", help="project name to show (default: the folder name)")
    parser.add_argument(
        "--data-date",
        type=date.fromisoformat,
        help="status date, YYYY-MM-DD. Required unless the project has a .xer schedule.",
    )
    arguments = parser.parse_args()

    if arguments.project:
        folder = arguments.project.expanduser().resolve()
        if not folder.is_dir():
            raise SystemExit(f"Not a folder: {folder}")
        files, drawings, paths = find_project_files(folder)
        if not files and not drawings:
            raise SystemExit(f"No project files found in {folder}. See the README for names.")
        name, note, images = (
            arguments.name or folder.name,
            f"Imported from {folder.name}",
            LOCAL_IMAGES,
        )
    else:
        files, drawings = load_files("csv"), load_drawings()
        paths = {
            drawing.filename: SAMPLE_DATA_DIR / "documents" / drawing.filename
            for drawing in drawings
        }
        name, note, images = (
            "Cedar Point Office Building",
            "Fictional sample project",
            SAMPLE_IMAGES,
        )

    bundle = build_snapshot(files, drawings)
    snapshot = bundle.snapshot
    if arguments.data_date:
        snapshot.data_date = arguments.data_date
    elif not arguments.project:
        snapshot.data_date = date.fromisoformat(json.loads(EXPECTED_PATH.read_text())["data_date"])
    if snapshot.data_date is None:
        raise SystemExit(
            "No data date: pass --data-date YYYY-MM-DD (a .xer schedule supplies one)."
        )
    for problem in bundle.errors:
        print(f"error: {problem}")
    for problem in bundle.warnings:
        print(f"warning: {problem}")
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
            "name": name,
            "note": note,
            "data_date": iso(snapshot.data_date),
            "start": iso(min(starts, default=snapshot.data_date)),
            "finish": iso(max(finishes, default=snapshot.data_date)),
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
        "sheets": render_sheets(snapshot, paths, images),
        "conflicts": conflicts,
        "skipped": [
            {"rule_id": s.rule_id, "item_id": s.item_id, "reason": s.reason} for s in result.skipped
        ],
        "warnings": [str(warning) for warning in bundle.warnings],
        "errors": [str(error) for error in bundle.errors],
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1) + "\n"
    targets = [PROJECT_JSON] if arguments.project else [SAMPLE_JSON, PROJECT_JSON]
    for target in targets:
        target.write_text(text)
    print(
        f"{name}: {len(activities)} activities, {len(conflicts)} conflicts, "
        f"{len(data['sheets'])} drawing sheets, {len(bundle.errors)} import errors, "
        f"{len(bundle.warnings)} warnings"
    )
    print("Wrote " + ", ".join(str(t.relative_to(BACKEND_DIR.parent)) for t in targets))


if __name__ == "__main__":
    main()
