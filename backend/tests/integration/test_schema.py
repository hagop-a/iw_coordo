from datetime import date

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import Base
from app.core.org import DEFAULT_ORG_ID, get_current_org
from app.models import (
    EMBEDDING_DIMENSIONS,
    Activity,
    ActivityDependency,
    Document,
    DocumentChunk,
    Organization,
    Project,
)
from tests.conftest import alembic_config

pytestmark = pytest.mark.integration


def _project(db: Session) -> Project:
    project = Project(org_id=DEFAULT_ORG_ID, name="Test", data_date=date(2027, 1, 4))
    db.add(project)
    db.flush()
    return project


def _activity(db: Session, project: Project, external_id: str) -> Activity:
    activity = Activity(
        org_id=project.org_id, project_id=project.id, external_id=external_id, name=external_id
    )
    db.add(activity)
    db.flush()
    return activity


def test_every_table_except_organizations_has_org_id():
    for table in Base.metadata.sorted_tables:
        if table.name != "organizations":
            assert "org_id" in table.columns, table.name


def test_migrations_match_models(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


def test_migrations_downgrade_and_upgrade_again(engine, database_url):
    config = alembic_config(database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_default_org_is_seeded(db):
    assert get_current_org() == DEFAULT_ORG_ID
    assert db.get(Organization, DEFAULT_ORG_ID) is not None


def test_duplicate_external_id_is_rejected(db):
    project = _project(db)
    _activity(db, project, "A100")
    with pytest.raises(IntegrityError):
        _activity(db, project, "A100")


def test_invalid_relationship_type_is_rejected(db):
    project = _project(db)
    first, second = _activity(db, project, "A1"), _activity(db, project, "A2")
    db.add(
        ActivityDependency(
            org_id=project.org_id,
            project_id=project.id,
            predecessor_id=first.id,
            successor_id=second.id,
            type="XX",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_deleting_a_project_removes_its_records(db):
    project = _project(db)
    activity = _activity(db, project, "A1")
    activity_id = activity.id
    db.delete(project)
    db.flush()
    db.expire_all()
    assert db.get(Activity, activity_id) is None


def test_vector_similarity_query_orders_by_distance(db):
    project = _project(db)
    document = Document(
        org_id=project.org_id, project_id=project.id, filename="a.txt", storage_path="a.txt"
    )
    db.add(document)
    db.flush()

    near = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
    far = [0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
    for index, (text, embedding) in enumerate((("far", far), ("near", near))):
        db.add(
            DocumentChunk(
                org_id=project.org_id,
                project_id=project.id,
                document_id=document.id,
                chunk_index=index,
                text=text,
                embedding=embedding,
            )
        )
    db.flush()

    closest = db.scalars(
        select(DocumentChunk).order_by(DocumentChunk.embedding.cosine_distance(near)).limit(1)
    ).one()
    assert closest.text == "near"
