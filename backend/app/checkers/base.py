"""Shared output of every checker. New checkers, such as SpatialChecker, only return this."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from app.domain.enums import ConflictType
from app.domain.records import UNASSIGNED_PARTY, ProjectSnapshot

# Source kinds that are items a person works on, rather than links between items.
ITEM_KINDS = {"activity", "submittal", "procurement_item", "design_member", "shop_member"}


@dataclass(frozen=True)
class SourceRecord:
    """A citation: which record a finding rests on and where that record came from."""

    kind: str
    external_id: str
    source_ref: str = ""
    name: str = ""
    # Set for records read from a drawing, so a reviewer can be shown the spot on the page.
    document: str = ""
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "kind": self.kind,
            "external_id": self.external_id,
            "source_ref": self.source_ref,
            "name": self.name,
        }
        if self.document:
            data["document"] = self.document
        if self.page is not None:
            data["page"] = self.page
        if self.bbox is not None:
            data["bbox"] = list(self.bbox)
        return data


@dataclass(frozen=True)
class DetectedConflict:
    type: ConflictType
    rule_id: str
    title: str
    sources: tuple[SourceRecord, ...]
    # JSON-safe values computed by the checker. The LLM may repeat these but never derives new ones.
    facts: dict[str, Any] = field(default_factory=dict)
    slip_days: int | None = None
    latest_feasible_date: date | None = None
    blocking_action: str | None = None
    parties: tuple[str, ...] = ()

    @property
    def affected_item_ids(self) -> list[str]:
        return [source.external_id for source in self.sources if source.kind in ITEM_KINDS]

    @property
    def fingerprint(self) -> str:
        """Identity across re-runs: the rule plus the records involved, not their dates."""
        keys = sorted(f"{source.kind}:{source.external_id}" for source in self.sources)
        return hashlib.sha256("|".join([self.rule_id, *keys]).encode()).hexdigest()

    @property
    def evidence(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "facts": self.facts,
            "sources": [source.to_dict() for source in self.sources],
        }

    @property
    def evidence_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.evidence, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class SkippedCheck:
    """A rule that could not be evaluated, so that missing data never reads as "no conflict"."""

    rule_id: str
    item_id: str
    reason: str


@dataclass
class CheckResult:
    conflicts: list[DetectedConflict] = field(default_factory=list)
    skipped: list[SkippedCheck] = field(default_factory=list)


class Checker(Protocol):
    name: str

    def check(self, snapshot: ProjectSnapshot) -> CheckResult: ...


def known_parties(*parties: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(party for party in parties if party != UNASSIGNED_PARTY))
