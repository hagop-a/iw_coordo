#!/usr/bin/env python3
"""Measure conflict detection against the hand-written list of seeded conflicts.

Run from backend/: python eval/run_eval.py [--schedule csv|xer] [--show-conflicts]

The sample project's schedule, submittal and procurement files are checked together with its
steel design drawings and the S-03 shop drawings. Exits non-zero if recall is below 100%, a
conflict is unexpected, a slip value is wrong, or a drawing value was read wrong.

A perfect score shows that the rules still detect these scenarios. Because the same author wrote
the rules and the scenarios, it says little about accuracy on real project data.
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.checkers.base import CheckResult, DetectedConflict  # noqa: E402
from app.checkers.registry import run_checkers  # noqa: E402
from app.domain.enums import DrawingRole, FileKind  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402
from app.parsers.drawings import DrawingFile  # noqa: E402

SAMPLE_DATA_DIR = BACKEND_DIR.parent / "sample_data"
DRAWINGS = (
    (DrawingRole.DESIGN, "structural_framing_plans_S-104_to_S-106.pdf"),
    (DrawingRole.SHOP, "S-03_steel_shop_drawings_L4-L6.pdf"),
)
EXPECTED_PATH = Path(__file__).resolve().parent / "expected_conflicts.json"


@dataclass
class EvalReport:
    schedule: str
    expected_count: int
    detected_count: int
    true_positive_ids: list[str] = field(default_factory=list)
    missed: list[dict] = field(default_factory=list)
    false_positives: list[DetectedConflict] = field(default_factory=list)
    slip_mismatches: list[str] = field(default_factory=list)
    value_mismatches: list[str] = field(default_factory=list)
    import_warnings: list[str] = field(default_factory=list)
    check_result: CheckResult | None = None

    @property
    def recall(self) -> float:
        return len(self.true_positive_ids) / self.expected_count if self.expected_count else 1.0

    @property
    def precision(self) -> float:
        return len(self.true_positive_ids) / self.detected_count if self.detected_count else 1.0

    @property
    def passed(self) -> bool:
        return not (
            self.missed or self.false_positives or self.slip_mismatches or self.value_mismatches
        )


def load_files(schedule: str, directory: Path = SAMPLE_DATA_DIR) -> dict:
    kinds = {
        FileKind.GATES_CSV: "gates.csv",
        FileKind.SUBMITTALS_CSV: "submittals.csv",
        FileKind.PROCUREMENT_CSV: "procurement.csv",
    }
    if schedule == "xer":
        kinds[FileKind.SCHEDULE_XER] = "schedule.xer"
    else:
        kinds[FileKind.ACTIVITIES_CSV] = "activities.csv"
        kinds[FileKind.DEPENDENCIES_CSV] = "dependencies.csv"
    return {kind: (name, (directory / name).read_bytes()) for kind, name in kinds.items()}


def load_drawings(directory: Path = SAMPLE_DATA_DIR / "documents") -> list[DrawingFile]:
    return [DrawingFile(role, name, (directory / name).read_bytes()) for role, name in DRAWINGS]


def conflict_key(rule_id: str, records) -> tuple[str, frozenset[str]]:
    return (rule_id, frozenset(records))


def compare(result: CheckResult, expected: list[dict], schedule: str = "csv") -> EvalReport:
    report = EvalReport(schedule, len(expected), len(result.conflicts), check_result=result)
    detected = {
        conflict_key(conflict.rule_id, conflict.affected_item_ids): conflict
        for conflict in result.conflicts
    }
    matched = set()
    for item in expected:
        key = conflict_key(item["rule_id"], item["records"])
        conflict = detected.get(key)
        if conflict is None:
            report.missed.append(item)
            continue
        matched.add(key)
        report.true_positive_ids.append(item["id"])
        if conflict.slip_days != item["expected_slip_days"]:
            report.slip_mismatches.append(
                f"{item['id']}: expected {item['expected_slip_days']}, got {conflict.slip_days}"
            )
        if "expected_values" in item:
            expected_values = item["expected_values"]
            found = {
                "design": conflict.facts.get("design_value"),
                "shop": conflict.facts.get("shop_value"),
            }
            if found != expected_values:
                report.value_mismatches.append(
                    f"{item['id']}: expected {expected_values}, got {found}"
                )
    report.false_positives = [conflict for key, conflict in detected.items() if key not in matched]
    return report


def evaluate(schedule: str = "csv") -> EvalReport:
    bundle = build_snapshot(load_files(schedule), load_drawings())
    if not bundle.ok:
        details = "\n".join(str(error) for error in bundle.errors)
        raise SystemExit(f"Sample data failed validation:\n{details}")

    specification = json.loads(EXPECTED_PATH.read_text())
    bundle.snapshot.data_date = date.fromisoformat(specification["data_date"])
    report = compare(run_checkers(bundle.snapshot), specification["conflicts"], schedule)
    report.import_warnings = [str(warning) for warning in bundle.warnings]
    return report


def print_report(report: EvalReport, show_conflicts: bool = False) -> None:
    print(f"\nSchedule source: {report.schedule}")
    print(f"Expected {report.expected_count}, detected {report.detected_count}")
    print(f"Precision: {report.precision:.1%}")
    print(f"Recall:    {report.recall:.1%}")

    print(f"\nMissed ({len(report.missed)}):")
    for item in report.missed:
        print(f"  {item['rule_id']} {item['id']}: {item['scenario']}")
    print(f"\nFalse positives ({len(report.false_positives)}):")
    for conflict in report.false_positives:
        print(f"  {conflict.rule_id} {conflict.affected_item_ids}: {conflict.title}")
    print(f"\nSlip mismatches ({len(report.slip_mismatches)}):")
    for mismatch in report.slip_mismatches:
        print(f"  {mismatch}")
    print(f"\nDrawing value mismatches ({len(report.value_mismatches)}):")
    for mismatch in report.value_mismatches:
        print(f"  {mismatch}")
    print(f"\nImport warnings ({len(report.import_warnings)}):")
    for warning in report.import_warnings:
        print(f"  {warning}")

    skipped = report.check_result.skipped if report.check_result else []
    print(f"\nChecks that could not run for missing data ({len(skipped)}):")
    for check in skipped:
        print(f"  {check.rule_id} {check.item_id}: {check.reason}")

    if show_conflicts and report.check_result:
        print(f"\nDetected conflicts ({len(report.check_result.conflicts)}):")
        for conflict in report.check_result.conflicts:
            print(f"  {conflict.rule_id}  {conflict.title}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", choices=("csv", "xer", "both"), default="both")
    parser.add_argument(
        "--show-conflicts", action="store_true", help="list every detected conflict"
    )
    arguments = parser.parse_args()

    schedules = ("csv", "xer") if arguments.schedule == "both" else (arguments.schedule,)
    reports = [evaluate(schedule) for schedule in schedules]
    for report in reports:
        print_report(report, arguments.show_conflicts)
    return 0 if all(report.passed for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
