"""Deterministic severity. The thresholds are placeholders for industry experts to review."""

from app.domain.enums import Severity

CRITICAL_SLIP_DAYS = 30
HIGH_SLIP_DAYS = 14
MEDIUM_SLIP_DAYS = 5
CYCLE_RULE = "SEQ-04"


def classify_severity(
    rule_id: str, slip_days: int | None, hits_milestone: bool = False
) -> Severity:
    if rule_id == CYCLE_RULE or hits_milestone:
        return Severity.CRITICAL
    slip = slip_days or 0
    if slip >= CRITICAL_SLIP_DAYS:
        return Severity.CRITICAL
    if slip >= HIGH_SLIP_DAYS:
        return Severity.HIGH
    if slip >= MEDIUM_SLIP_DAYS:
        return Severity.MEDIUM
    return Severity.LOW
