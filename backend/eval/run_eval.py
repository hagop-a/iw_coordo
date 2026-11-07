#!/usr/bin/env python3
"""Measure conflict detection against the hand-written list of seeded conflicts.

Run from backend/: python eval/run_eval.py [--schedule csv|xer]

Exits non-zero if recall is below 100%, a conflict is unexpected, or a slip value is wrong.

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
from app.domain.enums import FileKind  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402

SAMPLE_DATA_DIR = BACKEND_DIR.parent / "sample_data"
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
    check_result: CheckResult | None = None

    @property
    def recall(self) -> float:
        return len(self.true_positive_ids) / self.expected_count if self.expected_count else 1.0

    @property
    def precision(self) -> float:
        return len(self.true_positive_ids) / self.detected_count if self.detected_count else 1.0

    @property
    def passed(self) -> bool:
        return not (self.missed or self.false_positives or self.slip_mismatches)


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
    report.false_positives = [conflict for key, conflict in detected.items() if key not in matched]
    return report


def evaluate(schedule: str = "csv") -> EvalReport:
    bundle = build_snapshot(load_files(schedule))
    if not bundle.ok:
        details = "\n".join(str(error) for error in bundle.errors)
        raise SystemExit(f"Sample data failed validation:\n{details}")

    specification = json.loads(EXPECTED_PATH.read_text())
    bundle.snapshot.data_date = date.fromisoformat(specification["data_date"])
    return compare(run_checkers(bundle.snapshot), specification["conflicts"], schedule)


def print_report(report: EvalReport) -> None:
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

    skipped = report.check_result.skipped if report.check_result else []
    print(f"\nChecks that could not run for missing data ({len(skipped)}):")
    for check in skipped:
        print(f"  {check.rule_id} {check.item_id}: {check.reason}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", choices=("csv", "xer", "both"), default="both")
    arguments = parser.parse_args()

    schedules = ("csv", "xer") if arguments.schedule == "both" else (arguments.schedule,)
    reports = [evaluate(schedule) for schedule in schedules]
    for report in reports:
        print_report(report)
    return 0 if all(report.passed for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
