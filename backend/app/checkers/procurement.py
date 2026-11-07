"""Procurement checker: rules PROC-01 through PROC-03.

ASSUMPTION: lead_time_days are calendar days from order placement to arrival on site.
ASSUMPTION: an order can be placed the same day its submittal is approved, with no buffer.
ASSUMPTION: delivery on the morning of the install start is on time, so only a strictly later
delivery conflicts with installation.
"""

from datetime import date, timedelta

from app.checkers.base import (
    CheckResult,
    DetectedConflict,
    SkippedCheck,
    SourceRecord,
    known_parties,
)
from app.checkers.common import deadline_sentence, effective_approval_date
from app.domain.enums import ConflictType
from app.domain.records import ProcurementRecord, ProjectSnapshot


def _item_source(item: ProcurementRecord) -> SourceRecord:
    return SourceRecord("procurement_item", item.external_id, item.source_ref, item.name)


class ProcurementChecker:
    name = "procurement"

    def check(self, snapshot: ProjectSnapshot) -> CheckResult:
        result = CheckResult()
        activities = {activity.external_id: activity for activity in snapshot.activities}
        submittals = {submittal.external_id: submittal for submittal in snapshot.submittals}

        for item in snapshot.procurement:
            self._check_order_timing(item, snapshot.data_date, result)
            self._check_approval_timing(item, submittals, snapshot.data_date, result)
            self._check_delivery_timing(item, activities, snapshot.data_date, result)
        return result

    def _check_order_timing(self, item, data_date, result: CheckResult) -> None:
        """PROC-01: an order placed on its date cannot arrive by the required on-site date."""
        # ASSUMPTION: an item not yet ordered can be ordered no earlier than the data date.
        order_date = item.order_date or data_date
        if order_date is None or item.required_on_site_date is None:
            reason = "missing order date" if order_date is None else "missing required on-site date"
            result.skipped.append(SkippedCheck("PROC-01", item.external_id, reason))
            return

        arrival = order_date + timedelta(days=item.lead_time_days)
        if arrival <= item.required_on_site_date:
            return

        slip = (arrival - item.required_on_site_date).days
        latest_order = item.required_on_site_date - timedelta(days=item.lead_time_days)
        result.conflicts.append(
            DetectedConflict(
                type=ConflictType.PROCUREMENT,
                rule_id="PROC-01",
                title=f"'{item.name}' arrives {slip} days after its required on-site date",
                sources=(_item_source(item),),
                facts={
                    "order_date": _iso(item.order_date),
                    "order_date_used": order_date.isoformat(),
                    "lead_time_days": item.lead_time_days,
                    "projected_arrival": arrival.isoformat(),
                    "required_on_site_date": item.required_on_site_date.isoformat(),
                    "data_date": _iso(data_date),
                },
                slip_days=slip,
                latest_feasible_date=latest_order,
                blocking_action=deadline_sentence(
                    f"Place the order for '{item.name}'", latest_order, data_date
                ),
                parties=known_parties(item.party),
            )
        )

    def _check_approval_timing(self, item, submittals, data_date, result: CheckResult) -> None:
        """PROC-02: the submittal is approved after the last date the item can be ordered."""
        if not item.linked_submittal_id:
            return
        submittal = submittals.get(item.linked_submittal_id)
        if submittal is None:
            return

        approval = effective_approval_date(submittal, data_date)
        if approval is None or item.required_on_site_date is None:
            reason = "missing approval dates" if approval is None else "missing on-site date"
            result.skipped.append(SkippedCheck("PROC-02", item.external_id, reason))
            return

        latest_order = item.required_on_site_date - timedelta(days=item.lead_time_days)
        if approval <= latest_order:
            return

        slip = (approval - latest_order).days
        result.conflicts.append(
            DetectedConflict(
                type=ConflictType.PROCUREMENT,
                rule_id="PROC-02",
                title=(
                    f"Submittal '{submittal.name}' is approved {slip} days after "
                    f"'{item.name}' must be ordered"
                ),
                sources=(
                    SourceRecord(
                        "submittal", submittal.external_id, submittal.source_ref, submittal.name
                    ),
                    _item_source(item),
                ),
                facts={
                    "submittal_status": submittal.status.value,
                    "required_approval_date": _iso(submittal.required_approval_date),
                    "approved_date": _iso(submittal.approved_date),
                    "effective_approval_date": approval.isoformat(),
                    "lead_time_days": item.lead_time_days,
                    "required_on_site_date": item.required_on_site_date.isoformat(),
                    "latest_order_date": latest_order.isoformat(),
                    "data_date": _iso(data_date),
                },
                slip_days=slip,
                latest_feasible_date=latest_order,
                blocking_action=deadline_sentence(
                    f"Get submittal '{submittal.name}' approved", latest_order, data_date
                ),
                parties=known_parties(submittal.party, item.party),
            )
        )

    def _check_delivery_timing(self, item, activities, data_date, result: CheckResult) -> None:
        """PROC-03: the item is delivered after its installation is scheduled to start."""
        if not item.install_activity_id:
            return
        install = activities.get(item.install_activity_id)
        if install is None or install.is_complete:
            return

        # ASSUMPTION: with no vendor date, delivery is the order date plus the lead time.
        delivery = item.expected_delivery
        if delivery is None and item.order_date:
            delivery = item.order_date + timedelta(days=item.lead_time_days)
        start = install.effective_start
        if delivery is None or start is None:
            reason = "missing delivery date" if delivery is None else "missing install start"
            result.skipped.append(SkippedCheck("PROC-03", item.external_id, reason))
            return
        if delivery <= start:
            return

        slip = (delivery - start).days
        result.conflicts.append(
            DetectedConflict(
                type=ConflictType.PROCUREMENT,
                rule_id="PROC-03",
                title=f"'{item.name}' is delivered {slip} days after '{install.name}' starts",
                sources=(
                    _item_source(item),
                    SourceRecord("activity", install.external_id, install.source_ref, install.name),
                ),
                facts={
                    "expected_delivery": _iso(item.expected_delivery),
                    "delivery_date_used": delivery.isoformat(),
                    "install_start": start.isoformat(),
                    "data_date": _iso(data_date),
                },
                slip_days=slip,
                latest_feasible_date=start,
                blocking_action=deadline_sentence(
                    f"Secure delivery of '{item.name}'", start, data_date
                )
                + f" Otherwise move '{install.name}' to {delivery.isoformat()} or later.",
                parties=known_parties(item.party, install.party),
            )
        )


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None
