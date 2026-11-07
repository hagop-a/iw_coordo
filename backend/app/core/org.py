"""Org scoping seam. Authentication will replace get_current_org without touching its callers."""

import uuid

# Seeded by the initial migration.
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


def get_current_org() -> uuid.UUID:
    return DEFAULT_ORG_ID
