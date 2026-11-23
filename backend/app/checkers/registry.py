"""The checkers run during analysis. Adding one here is all a new checker needs."""

from app.checkers.base import Checker, CheckResult
from app.checkers.procurement import ProcurementChecker
from app.checkers.sequence import SequenceChecker
from app.checkers.shop_drawings import ShopDrawingChecker
from app.domain.records import ProjectSnapshot

CHECKERS: tuple[Checker, ...] = (SequenceChecker(), ProcurementChecker(), ShopDrawingChecker())


def run_checkers(snapshot: ProjectSnapshot) -> CheckResult:
    combined = CheckResult()
    for checker in CHECKERS:
        result = checker.check(snapshot)
        combined.conflicts.extend(result.conflicts)
        combined.skipped.extend(result.skipped)
    combined.conflicts.sort(key=lambda conflict: (conflict.rule_id, conflict.fingerprint))
    return combined
