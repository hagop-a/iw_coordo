from datetime import date
from pathlib import Path

import pytest

from app.checkers.registry import run_checkers
from app.core.org import DEFAULT_ORG_ID
from app.domain.enums import FileKind
from app.models import Project
from app.parsers.bundle import build_snapshot
from app.parsers.store import load_snapshot, replace_project_data

pytestmark = pytest.mark.integration

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[3] / "sample_data"
FILES = {
    FileKind.ACTIVITIES_CSV: "activities.csv",
    FileKind.DEPENDENCIES_CSV: "dependencies.csv",
    FileKind.GATES_CSV: "gates.csv",
    FileKind.SUBMITTALS_CSV: "submittals.csv",
    FileKind.PROCUREMENT_CSV: "procurement.csv",
}


def test_stored_sample_project_produces_the_same_conflicts(db):
    files = {kind: (name, (SAMPLE_DATA_DIR / name).read_bytes()) for kind, name in FILES.items()}
    bundle = build_snapshot(files)
    assert bundle.ok

    bundle.snapshot.data_date = date(2027, 1, 4)
    project = Project(org_id=DEFAULT_ORG_ID, name="Cedar Point")
    db.add(project)
    db.flush()
    replace_project_data(db, project, bundle.snapshot)

    stored = load_snapshot(db, project)

    def summary(snapshot):
        return {
            (conflict.fingerprint, conflict.slip_days, conflict.evidence_hash)
            for conflict in run_checkers(snapshot).conflicts
        }

    assert len(summary(stored)) == 17
    assert summary(stored) == summary(bundle.snapshot)
