"""The facts the assistant may use about a project, and nothing else.

Every value here was produced by the deterministic engine: the parsers, the checkers and the
float calculation. Until the analysis job stores conflicts in the database, the source is the
project data that scripts/export_demo.py writes for the frontend, so the assistant always talks
about exactly what the user sees on screen.

The model receives this context as JSON and is told to repeat its values, never to derive new
ones. app.ai.guards checks the answer against the same context.
"""

import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings

REPO_DIR = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_DIR / "frontend" / "src" / "data"
# project.json is what the frontend shows; it is git-ignored, so a fresh checkout has only the
# committed sample.
DATA_FILES = ("project.json", "sample.json")


class ProjectDataMissing(Exception):
    """No exported project data was found, so there is nothing for the assistant to explain."""


@dataclass(frozen=True)
class RecordRef:
    """Something an answer may cite: an activity, submittal, procurement item or drawing member."""

    id: str
    kind: str
    label: str
    source_ref: str = ""


@dataclass(frozen=True)
class ProjectData:
    raw: dict[str, Any]
    path: Path

    @property
    def name(self) -> str:
        return self.raw["project"]["name"]

    @property
    def conflicts(self) -> list[dict[str, Any]]:
        return self.raw.get("conflicts", [])

    def conflict(self, conflict_id: str) -> dict[str, Any] | None:
        return next((c for c in self.conflicts if c["id"] == conflict_id), None)

    def records(self) -> dict[str, RecordRef]:
        """Every record the context mentions, by id, for resolving an answer's citations."""
        refs: dict[str, RecordRef] = {}
        for activity in self.raw.get("activities", []):
            refs[activity["id"]] = RecordRef(activity["id"], "activity", activity["name"])
        for submittal in self.raw.get("submittals", []):
            refs[submittal["id"]] = RecordRef(submittal["id"], "submittal", submittal["name"])
        for item in self.raw.get("procurement", []):
            refs[item["id"]] = RecordRef(item["id"], "procurement_item", item["name"])
        for conflict in self.conflicts:
            for source in conflict["sources"]:
                if source["kind"] in ("dependency", "gate"):
                    continue
                existing = refs.get(source["external_id"])
                refs[source["external_id"]] = RecordRef(
                    source["external_id"],
                    source["kind"],
                    source.get("name") or (existing.label if existing else ""),
                    source.get("source_ref", ""),
                )
        return refs


def data_dir() -> Path:
    configured = get_settings().ai_project_data_dir
    return Path(configured).expanduser() if configured else DEFAULT_DATA_DIR


def load_project_data(directory: Path | None = None) -> ProjectData:
    """The current project's exported data, reread whenever the export is rerun."""
    directory = directory or data_dir()
    for name in DATA_FILES:
        path = directory / name
        if path.exists():
            return _load(path, path.stat().st_mtime_ns)
    raise ProjectDataMissing(
        f"no project data in {directory}; run backend/scripts/export_demo.py first"
    )


@cache
def _load(path: Path, _mtime_ns: int) -> ProjectData:
    return ProjectData(json.loads(path.read_text()), path)


@dataclass(frozen=True)
class AssistantContext:
    """The JSON the model reads, plus what an answer built from it is allowed to cite."""

    text: str
    issue_ids: frozenset[str]
    records: dict[str, RecordRef] = field(default_factory=dict)


def _issue(conflict: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": conflict["id"],
        "rule_id": conflict["rule_id"],
        "rule": conflict["rule"],
        "category": conflict["type"],
        "severity": conflict["severity"],
        "title": conflict["title"],
        "slip_days": conflict["slip_days"],
        "latest_feasible_date": conflict["latest_feasible_date"],
        "required_action": conflict["blocking_action"],
        "responsible_parties": conflict["parties"],
        "facts": conflict["facts"],
        "sources": [
            {
                key: source[key]
                for key in ("kind", "external_id", "name", "source_ref", "document", "page")
                if source.get(key) not in (None, "")
            }
            for source in conflict["sources"]
        ],
        "directly_affected_activities": conflict["activity_ids"],
        "downstream_activity_count": len(conflict["downstream_ids"]),
        "downstream_activities": conflict["downstream_ids"],
    }


def _activity(activity: dict[str, Any]) -> dict[str, Any]:
    row = {
        "id": activity["id"],
        "name": activity["name"],
        "party": activity["party"],
        "status": activity["status"],
        "start": activity["start"],
        "finish": activity["finish"],
        "duration_days": activity["duration"],
        "total_float_days": activity["total_float"],
        "critical": activity["critical"],
    }
    if activity["milestone"]:
        row["milestone"] = True
    return row


def build_context(project: ProjectData, focus_issue_id: str | None = None) -> AssistantContext:
    raw = project.raw
    context: dict[str, Any] = {
        "project": raw["project"],
        "focus_issue_id": focus_issue_id,
        "issues": [_issue(conflict) for conflict in raw.get("conflicts", [])],
        "activities": [_activity(activity) for activity in raw.get("activities", [])],
        "submittals": raw.get("submittals", []),
        "procurement": raw.get("procurement", []),
        "drawing_sheets": [
            {key: sheet[key] for key in ("sheet", "document", "page", "role", "level")}
            for sheet in raw.get("sheets", [])
        ],
        "checks_not_run": raw.get("skipped", []),
        "import_problems": {
            "error_count": len(raw.get("errors") or []),
            "warning_count": len(raw.get("warnings", [])),
            "examples": [*(raw.get("errors") or []), *raw.get("warnings", [])][:10],
        },
    }
    return AssistantContext(
        text=json.dumps(context, separators=(",", ":")),
        issue_ids=frozenset(conflict["id"] for conflict in project.conflicts),
        records=project.records(),
    )
