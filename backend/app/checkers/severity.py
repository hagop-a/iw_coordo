"""Deterministic severity. The thresholds are placeholders for industry experts to review."""

from app.domain.enums import Severity

CRITICAL_SLIP_DAYS = 30
HIGH_SLIP_DAYS = 14
MEDIUM_SLIP_DAYS = 5
CYCLE_RULE = "SEQ-04"
# Shop drawing rules have no schedule slip; their severity comes from what is wrong.
HIGH_TOS_DIFFERENCE_IN = 1.0


def classify_severity(
    rule_id: str,
    slip_days: int | None,
    hits_milestone: bool = False,
    facts: dict | None = None,
) -> Severity:
    if rule_id.startswith("STL-"):
        return _shop_drawing_severity(rule_id, facts or {})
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


def _shop_drawing_severity(rule_id: str, facts: dict) -> Severity:
    if rule_id == "STL-01":
        return Severity.MEDIUM if facts.get("weight_change") == "heavier" else Severity.HIGH
    if rule_id in ("STL-02", "STL-06"):
        # A missing or misplaced member changes what is erected and where its connections go.
        return Severity.HIGH
    if rule_id == "STL-04":
        difference = abs(facts.get("difference_in") or 0)
        return Severity.HIGH if difference >= HIGH_TOS_DIFFERENCE_IN else Severity.MEDIUM
    return Severity.MEDIUM
