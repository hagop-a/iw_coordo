"""Sequence checker: rules SEQ-01 through SEQ-04.

Date conventions used by every rule:

ASSUMPTION: an activity may start on the same day its predecessor finishes when there is no lag.
Only a strictly earlier date is a conflict.
ASSUMPTION: lags and slips are calendar days. Work calendars are out of scope for the MVP, so a
lag expressed in working days reads shorter here than it runs on site.
ASSUMPTION: findings are suppressed only when every activity involved is already complete, since
nothing can be done about them. Work that started out of sequence is still reported.
"""

from datetime import date, timedelta

import networkx as nx

from app.checkers.base import (
    CheckResult,
    DetectedConflict,
    SkippedCheck,
    SourceRecord,
    known_parties,
)
from app.checkers.common import deadline_sentence, effective_approval_date
from app.domain.enums import ConflictType, RelationshipType
from app.domain.records import ActivityRecord, DependencyRecord, GateRecord, ProjectSnapshot


def _activity_source(activity: ActivityRecord) -> SourceRecord:
    return SourceRecord("activity", activity.external_id, activity.source_ref, activity.name)


def _dependency_source(dependency: DependencyRecord) -> SourceRecord:
    identity = f"{dependency.predecessor_id}->{dependency.successor_id}:{dependency.type.value}"
    return SourceRecord("dependency", identity, dependency.source_ref)


def _gate_source(gate: GateRecord) -> SourceRecord:
    identity = f"{gate.gate_activity_id}->{gate.gated_activity_id}"
    return SourceRecord("gate", identity, gate.source_ref)


def _cyclic_groups(snapshot: ProjectSnapshot) -> list[set[str]]:
    """Groups of activities connected by a dependency loop, including self-references."""
    graph = nx.DiGraph()
    graph.add_edges_from((dep.predecessor_id, dep.successor_id) for dep in snapshot.dependencies)
    return [
        group
        for group in nx.strongly_connected_components(graph)
        if len(group) > 1 or graph.has_edge(next(iter(group)), next(iter(group)))
    ]


def _relationship_dates(
    dependency: DependencyRecord, predecessor: ActivityRecord, successor: ActivityRecord
) -> tuple[date | None, str, date | None, str]:
    """Return the predecessor date and label, then the successor date and label, being compared."""
    match dependency.type:
        case RelationshipType.FS:
            pred_date, pred_label = predecessor.effective_finish, "finish"
            succ_date, succ_label = successor.effective_start, "start"
        case RelationshipType.SS:
            pred_date, pred_label = predecessor.effective_start, "start"
            succ_date, succ_label = successor.effective_start, "start"
        case RelationshipType.FF:
            pred_date, pred_label = predecessor.effective_finish, "finish"
            succ_date, succ_label = successor.effective_finish, "finish"
        case RelationshipType.SF:
            pred_date, pred_label = predecessor.effective_start, "start"
            succ_date, succ_label = successor.effective_finish, "finish"
    return pred_date, pred_label, succ_date, succ_label


class SequenceChecker:
    name = "sequence"

    def check(self, snapshot: ProjectSnapshot) -> CheckResult:
        result = CheckResult()
        activities = {activity.external_id: activity for activity in snapshot.activities}
        cyclic_groups = _cyclic_groups(snapshot)

        self._check_cycles(snapshot, cyclic_groups, activities, result)
        self._check_logic(snapshot, cyclic_groups, activities, result)
        self._check_submittals(snapshot, activities, result)
        self._check_gates(snapshot, activities, result)
        return result

    def _check_logic(self, snapshot, cyclic_groups, activities, result: CheckResult) -> None:
        """SEQ-01: the relationship type and lag between two activities are not respected."""
        for dependency in snapshot.dependencies:
            # Dates inside a loop cannot all be satisfied. SEQ-04 reports the loop as one root
            # cause, rather than repeating it for each of its links.
            pair = {dependency.predecessor_id, dependency.successor_id}
            if any(pair <= group for group in cyclic_groups):
                continue

            predecessor = activities.get(dependency.predecessor_id)
            successor = activities.get(dependency.successor_id)
            if predecessor is None or successor is None:
                continue
            if predecessor.is_complete and successor.is_complete:
                continue

            pred_date, pred_label, succ_date, succ_label = _relationship_dates(
                dependency, predecessor, successor
            )
            identity = f"{dependency.predecessor_id}->{dependency.successor_id}"
            if pred_date is None or succ_date is None:
                result.skipped.append(SkippedCheck("SEQ-01", identity, "missing activity dates"))
                continue

            lag = timedelta(days=dependency.lag_days)
            earliest_compliant = pred_date + lag
            if succ_date >= earliest_compliant:
                continue

            latest_feasible = succ_date - lag
            slip = (earliest_compliant - succ_date).days
            relationship = dependency.type.value
            if predecessor.is_complete:
                action = (
                    f"Move the {succ_label} of '{successor.name}' to "
                    f"{earliest_compliant.isoformat()} or later."
                )
            else:
                action = deadline_sentence(
                    f"Bring the {pred_label} of '{predecessor.name}' forward, to be done",
                    latest_feasible,
                    snapshot.data_date,
                )
                action += (
                    f" Otherwise move the {succ_label} of '{successor.name}' to "
                    f"{earliest_compliant.isoformat()} or later."
                )

            result.conflicts.append(
                DetectedConflict(
                    type=ConflictType.SEQUENCE,
                    rule_id="SEQ-01",
                    title=(
                        f"'{successor.name}' is scheduled {slip} days ahead of "
                        f"'{predecessor.name}' ({relationship})"
                    ),
                    sources=(
                        _activity_source(predecessor),
                        _activity_source(successor),
                        _dependency_source(dependency),
                    ),
                    facts={
                        "relationship": relationship,
                        "lag_days": dependency.lag_days,
                        f"predecessor_{pred_label}": pred_date.isoformat(),
                        f"successor_{succ_label}": succ_date.isoformat(),
                        "earliest_compliant_date": earliest_compliant.isoformat(),
                        "data_date": _iso(snapshot.data_date),
                    },
                    slip_days=slip,
                    latest_feasible_date=latest_feasible,
                    blocking_action=action,
                    parties=known_parties(predecessor.party, successor.party),
                )
            )

    def _check_submittals(self, snapshot, activities, result: CheckResult) -> None:
        """SEQ-02: an activity starts before its linked submittal is, or is due to be, approved."""
        for submittal in snapshot.submittals:
            approval = effective_approval_date(submittal, snapshot.data_date)
            for activity_id in submittal.linked_activity_ids:
                activity = activities.get(activity_id)
                if activity is None:
                    continue
                if activity.is_complete and submittal.approved_date:
                    continue

                identity = f"{submittal.external_id}->{activity_id}"
                start = activity.effective_start
                if approval is None or start is None:
                    reason = "missing approval dates" if approval is None else "missing start date"
                    result.skipped.append(SkippedCheck("SEQ-02", identity, reason))
                    continue
                if start >= approval:
                    continue

                slip = (approval - start).days
                is_approved = submittal.approved_date is not None
                result.conflicts.append(
                    DetectedConflict(
                        type=ConflictType.SEQUENCE,
                        rule_id="SEQ-02",
                        title=(
                            f"'{activity.name}' starts {slip} days before submittal "
                            f"'{submittal.name}' is "
                            f"{'approved' if is_approved else 'due for approval'}"
                        ),
                        sources=(
                            SourceRecord(
                                "submittal",
                                submittal.external_id,
                                submittal.source_ref,
                                submittal.name,
                            ),
                            _activity_source(activity),
                        ),
                        facts={
                            "submittal_status": submittal.status.value,
                            "required_approval_date": _iso(submittal.required_approval_date),
                            "approved_date": _iso(submittal.approved_date),
                            "effective_approval_date": approval.isoformat(),
                            "activity_start": start.isoformat(),
                            "data_date": _iso(snapshot.data_date),
                        },
                        slip_days=slip,
                        latest_feasible_date=start,
                        blocking_action=deadline_sentence(
                            f"Get submittal '{submittal.name}' approved", start, snapshot.data_date
                        ),
                        parties=known_parties(submittal.party, activity.party),
                    )
                )

    def _check_gates(self, snapshot, activities, result: CheckResult) -> None:
        """SEQ-03: work starts before the inspection or approval gate it depends on finishes."""
        for gate in snapshot.gates:
            gated = activities.get(gate.gated_activity_id)
            gate_activity = activities.get(gate.gate_activity_id)
            if gated is None or gate_activity is None:
                continue
            if gated.is_complete and gate_activity.is_complete:
                continue

            start, gate_finish = gated.effective_start, gate_activity.effective_finish
            identity = f"{gate.gate_activity_id}->{gate.gated_activity_id}"
            if start is None or gate_finish is None:
                result.skipped.append(SkippedCheck("SEQ-03", identity, "missing activity dates"))
                continue
            if start >= gate_finish:
                continue

            slip = (gate_finish - start).days
            result.conflicts.append(
                DetectedConflict(
                    type=ConflictType.SEQUENCE,
                    rule_id="SEQ-03",
                    title=(
                        f"'{gated.name}' starts {slip} days before gate "
                        f"'{gate_activity.name}' finishes"
                    ),
                    sources=(
                        _activity_source(gate_activity),
                        _activity_source(gated),
                        _gate_source(gate),
                    ),
                    facts={
                        "gate_finish": gate_finish.isoformat(),
                        "gated_activity_start": start.isoformat(),
                        "data_date": _iso(snapshot.data_date),
                    },
                    slip_days=slip,
                    latest_feasible_date=start,
                    blocking_action=deadline_sentence(
                        f"Complete '{gate_activity.name}'", start, snapshot.data_date
                    ),
                    parties=known_parties(gate_activity.party, gated.party),
                )
            )

    def _check_cycles(self, snapshot, cyclic_groups, activities, result: CheckResult) -> None:
        """SEQ-04: one conflict per group of activities connected by a dependency loop."""
        for group in cyclic_groups:
            members = sorted(group)
            links = [
                dep
                for dep in snapshot.dependencies
                if dep.predecessor_id in group and dep.successor_id in group
            ]
            known = [activities[member] for member in members if member in activities]
            result.conflicts.append(
                DetectedConflict(
                    type=ConflictType.SEQUENCE,
                    rule_id="SEQ-04",
                    title=f"Circular dependency among {', '.join(members)}",
                    sources=(
                        *(_activity_source(activity) for activity in known),
                        *(_dependency_source(dep) for dep in links),
                    ),
                    facts={
                        "members": members,
                        "links": [
                            f"{dep.predecessor_id}->{dep.successor_id} ({dep.type.value})"
                            for dep in links
                        ],
                    },
                    blocking_action="Remove or re-sequence a link so the loop no longer closes.",
                    parties=known_parties(*(activity.party for activity in known)),
                )
            )


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None
