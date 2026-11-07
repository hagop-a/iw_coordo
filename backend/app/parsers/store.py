"""Moves validated records between the database and ProjectSnapshot."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.enums import (
    ActivityStatus,
    ActivityType,
    Discipline,
    RelationshipType,
    SubmittalStatus,
)
from app.domain.records import (
    ActivityRecord,
    DependencyRecord,
    GateRecord,
    ProcurementRecord,
    ProjectSnapshot,
    SubmittalRecord,
)
from app.models import (
    Activity,
    ActivityDependency,
    ActivityGate,
    Party,
    ProcurementItem,
    Project,
    Submittal,
    SubmittalActivity,
)


def replace_project_data(db: Session, project: Project, snapshot: ProjectSnapshot) -> None:
    """Replace a project's records with the snapshot, within the caller's transaction.

    Parties are kept rather than replaced so that existing conflicts keep their party links.
    Conflicts themselves are matched by fingerprint on external ids, so they survive this too.
    """
    scope = {"org_id": project.org_id, "project_id": project.id}

    for model in (
        ProcurementItem,
        SubmittalActivity,
        Submittal,
        ActivityGate,
        ActivityDependency,
        Activity,
    ):
        db.execute(delete(model).where(model.project_id == project.id))

    if snapshot.data_date and project.data_date is None:
        project.data_date = snapshot.data_date

    party_ids = {
        party.name: party.id
        for party in db.scalars(select(Party).where(Party.project_id == project.id))
    }

    def party_id(name: str, discipline: Discipline) -> uuid.UUID:
        if name not in party_ids:
            party = Party(name=name, discipline=discipline.value, **scope)
            db.add(party)
            db.flush()
            party_ids[name] = party.id
        return party_ids[name]

    activity_ids: dict[str, uuid.UUID] = {}
    for record in snapshot.activities:
        activity = Activity(
            external_id=record.external_id,
            name=record.name,
            party_id=party_id(record.party, record.discipline),
            planned_start=record.planned_start,
            planned_finish=record.planned_finish,
            actual_start=record.actual_start,
            actual_finish=record.actual_finish,
            status=record.status.value,
            activity_type=record.activity_type.value,
            is_milestone=record.is_milestone,
            source_ref=record.source_ref,
            **scope,
        )
        db.add(activity)
        db.flush()
        activity_ids[record.external_id] = activity.id

    for record in snapshot.dependencies:
        db.add(
            ActivityDependency(
                predecessor_id=activity_ids[record.predecessor_id],
                successor_id=activity_ids[record.successor_id],
                type=record.type.value,
                lag_days=record.lag_days,
                source_ref=record.source_ref,
                **scope,
            )
        )
    for record in snapshot.gates:
        db.add(
            ActivityGate(
                gated_activity_id=activity_ids[record.gated_activity_id],
                gate_activity_id=activity_ids[record.gate_activity_id],
                source_ref=record.source_ref,
                **scope,
            )
        )

    submittal_ids: dict[str, uuid.UUID] = {}
    for record in snapshot.submittals:
        submittal = Submittal(
            external_id=record.external_id,
            name=record.name,
            party_id=party_id(record.party, record.discipline),
            submitted_date=record.submitted_date,
            required_approval_date=record.required_approval_date,
            approved_date=record.approved_date,
            status=record.status.value,
            source_ref=record.source_ref,
            **scope,
        )
        db.add(submittal)
        db.flush()
        submittal_ids[record.external_id] = submittal.id
        for activity_external_id in record.linked_activity_ids:
            db.add(
                SubmittalActivity(
                    submittal_id=submittal.id,
                    activity_id=activity_ids[activity_external_id],
                    **scope,
                )
            )

    for record in snapshot.procurement:
        db.add(
            ProcurementItem(
                external_id=record.external_id,
                name=record.name,
                party_id=party_id(record.party, record.discipline),
                linked_submittal_id=(
                    submittal_ids[record.linked_submittal_id]
                    if record.linked_submittal_id
                    else None
                ),
                lead_time_days=record.lead_time_days,
                order_date=record.order_date,
                expected_delivery=record.expected_delivery,
                required_on_site_date=record.required_on_site_date,
                install_activity_id=(
                    activity_ids[record.install_activity_id] if record.install_activity_id else None
                ),
                inspection_activity_id=(
                    activity_ids[record.inspection_activity_id]
                    if record.inspection_activity_id
                    else None
                ),
                source_ref=record.source_ref,
                **scope,
            )
        )
    db.flush()


def load_snapshot(db: Session, project: Project) -> ProjectSnapshot:
    def rows(model):
        return list(db.scalars(select(model).where(model.project_id == project.id)))

    parties = {party.id: party for party in rows(Party)}
    activities = rows(Activity)
    external_ids = {activity.id: activity.external_id for activity in activities}
    submittals = rows(Submittal)
    submittal_external_ids = {submittal.id: submittal.external_id for submittal in submittals}

    linked: dict[uuid.UUID, list[str]] = {}
    for link in rows(SubmittalActivity):
        linked.setdefault(link.submittal_id, []).append(external_ids[link.activity_id])

    def party_fields(party_id: uuid.UUID | None) -> dict:
        party = parties.get(party_id)
        if party is None:
            return {}
        return {"party": party.name, "discipline": Discipline(party.discipline)}

    return ProjectSnapshot(
        data_date=project.data_date,
        activities=[
            ActivityRecord(
                external_id=row.external_id,
                name=row.name,
                planned_start=row.planned_start,
                planned_finish=row.planned_finish,
                actual_start=row.actual_start,
                actual_finish=row.actual_finish,
                status=ActivityStatus(row.status),
                activity_type=ActivityType(row.activity_type),
                is_milestone=row.is_milestone,
                source_ref=row.source_ref,
                **party_fields(row.party_id),
            )
            for row in activities
        ],
        dependencies=[
            DependencyRecord(
                predecessor_id=external_ids[row.predecessor_id],
                successor_id=external_ids[row.successor_id],
                type=RelationshipType(row.type),
                lag_days=row.lag_days,
                source_ref=row.source_ref,
            )
            for row in rows(ActivityDependency)
        ],
        gates=[
            GateRecord(
                gated_activity_id=external_ids[row.gated_activity_id],
                gate_activity_id=external_ids[row.gate_activity_id],
                source_ref=row.source_ref,
            )
            for row in rows(ActivityGate)
        ],
        submittals=[
            SubmittalRecord(
                external_id=row.external_id,
                name=row.name,
                submitted_date=row.submitted_date,
                required_approval_date=row.required_approval_date,
                approved_date=row.approved_date,
                status=SubmittalStatus(row.status),
                linked_activity_ids=tuple(sorted(linked.get(row.id, []))),
                source_ref=row.source_ref,
                **party_fields(row.party_id),
            )
            for row in submittals
        ],
        procurement=[
            ProcurementRecord(
                external_id=row.external_id,
                name=row.name,
                lead_time_days=row.lead_time_days,
                linked_submittal_id=submittal_external_ids.get(row.linked_submittal_id),
                order_date=row.order_date,
                expected_delivery=row.expected_delivery,
                required_on_site_date=row.required_on_site_date,
                install_activity_id=external_ids.get(row.install_activity_id),
                inspection_activity_id=external_ids.get(row.inspection_activity_id),
                source_ref=row.source_ref,
                **party_fields(row.party_id),
            )
            for row in rows(ProcurementItem)
        ],
    )
