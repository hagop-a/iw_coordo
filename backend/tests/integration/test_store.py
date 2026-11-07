from dataclasses import replace
from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.org import DEFAULT_ORG_ID
from app.domain.enums import ActivityStatus, Discipline, RelationshipType, SubmittalStatus
from app.domain.records import (
    ActivityRecord,
    DependencyRecord,
    GateRecord,
    ProcurementRecord,
    ProjectSnapshot,
    SubmittalRecord,
)
from app.models import Activity, Party, Project
from app.parsers.store import load_snapshot, replace_project_data

pytestmark = pytest.mark.integration


def _snapshot() -> ProjectSnapshot:
    return ProjectSnapshot(
        data_date=date(2027, 1, 4),
        activities=[
            ActivityRecord(
                "A1",
                "One",
                party="Acme",
                discipline=Discipline.GC,
                planned_start=date(2027, 1, 4),
                planned_finish=date(2027, 1, 8),
                status=ActivityStatus.IN_PROGRESS,
                source_ref="activities.csv:row 2",
            ),
            ActivityRecord("A2", "Two", party="Acme", discipline=Discipline.GC),
        ],  # fmt: skip
        dependencies=[
            DependencyRecord("A1", "A2", RelationshipType.SS, 3, "dependencies.csv:row 2")
        ],
        gates=[GateRecord("A2", "A1", "gates.csv:row 2")],
        submittals=[
            SubmittalRecord(
                "S1",
                "Duct",
                party="Bolt",
                discipline=Discipline.HVAC,
                status=SubmittalStatus.APPROVED,
                approved_date=date(2027, 1, 1),
                linked_activity_ids=("A1", "A2"),
                source_ref="submittals.csv:row 2",
            )
        ],  # fmt: skip
        procurement=[
            ProcurementRecord(
                "P1",
                "AHU",
                90,
                party="Bolt",
                discipline=Discipline.HVAC,
                linked_submittal_id="S1",
                install_activity_id="A1",
                inspection_activity_id="A2",
                source_ref="procurement.csv:row 2",
            )
        ],  # fmt: skip
    )


def _project(db) -> Project:
    project = Project(org_id=DEFAULT_ORG_ID, name="Store test")
    db.add(project)
    db.flush()
    return project


def test_snapshot_round_trips_through_the_database(db):
    project = _project(db)
    expected = _snapshot()
    replace_project_data(db, project, expected)

    loaded = load_snapshot(db, project)

    key = lambda record: record.external_id  # noqa: E731
    assert sorted(loaded.activities, key=key) == sorted(expected.activities, key=key)
    assert loaded.dependencies == expected.dependencies
    assert loaded.gates == expected.gates
    assert loaded.submittals == expected.submittals
    assert loaded.procurement == expected.procurement
    assert loaded.data_date == expected.data_date


def test_reimport_replaces_records_and_keeps_party_identity(db):
    project = _project(db)
    replace_project_data(db, project, _snapshot())
    party_id = db.scalar(select(Party.id).where(Party.name == "Acme"))

    smaller = _snapshot()
    smaller = replace(smaller, activities=smaller.activities[:1], dependencies=[], gates=[],
                      submittals=[], procurement=[])  # fmt: skip
    replace_project_data(db, project, smaller)

    count = db.scalar(
        select(func.count()).select_from(Activity).where(Activity.project_id == project.id)
    )  # noqa: E501
    assert count == 1
    assert db.scalar(select(Party.id).where(Party.name == "Acme")) == party_id


def test_import_sets_data_date_only_when_project_has_none(db):
    project = _project(db)
    replace_project_data(db, project, _snapshot())
    assert project.data_date == date(2027, 1, 4)

    later = replace(_snapshot(), data_date=date(2027, 6, 1))
    replace_project_data(db, project, later)
    assert project.data_date == date(2027, 1, 4)
