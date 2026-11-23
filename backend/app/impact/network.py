"""Schedule network analysis: total float, the critical path, and what lies downstream.

ASSUMPTION: durations, lags and float are calendar days, like the checkers.
ASSUMPTION: an activity's current dates (actual where known, else planned) are its early dates,
so total float is how far it can slip before it delays a successor or the project finish.
Negative float means the logic is already broken. Links inside a dependency loop are left out,
because a loop has no valid late dates; SEQ-04 reports the loop itself.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import networkx as nx

from app.domain.enums import RelationshipType
from app.domain.records import ActivityRecord, ProjectSnapshot


@dataclass(frozen=True)
class FloatResult:
    late_start: date
    late_finish: date
    total_float_days: int

    @property
    def critical(self) -> bool:
        return self.total_float_days <= 0


def _dependency_graph(snapshot: ProjectSnapshot) -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_nodes_from(activity.external_id for activity in snapshot.activities)
    for dependency in snapshot.dependencies:
        graph.add_edge(dependency.predecessor_id, dependency.successor_id, dependency=dependency)
    return graph


def _acyclic(graph: nx.DiGraph) -> nx.DiGraph:
    """The graph without links that sit inside a loop (both ends in the same strong component)."""
    component = {}
    for index, group in enumerate(nx.strongly_connected_components(graph)):
        for node in group:
            component[node] = index
    acyclic = graph.copy()
    acyclic.remove_edges_from([(a, b) for a, b in graph.edges if component[a] == component[b]])
    return acyclic


def total_float(snapshot: ProjectSnapshot) -> dict[str, FloatResult]:
    """Late dates and total float for every incomplete activity with dates."""
    activities = {
        activity.external_id: activity
        for activity in snapshot.activities
        if activity.effective_start and activity.effective_finish
    }
    if not activities:
        return {}
    project_finish = max(activity.effective_finish for activity in activities.values())
    graph = _acyclic(_dependency_graph(snapshot))

    def duration(activity: ActivityRecord) -> timedelta:
        return activity.effective_finish - activity.effective_start

    late_finish: dict[str, date] = {}
    late_start: dict[str, date] = {}
    for activity_id in reversed(list(nx.topological_sort(graph))):
        activity = activities.get(activity_id)
        if activity is None:
            continue
        finish = project_finish
        for successor_id in graph.successors(activity_id):
            if successor_id not in late_start:
                continue
            dependency = graph.edges[activity_id, successor_id]["dependency"]
            lag = timedelta(days=dependency.lag_days)
            bound = {
                RelationshipType.FS: late_start[successor_id] - lag,
                RelationshipType.SS: late_start[successor_id] - lag + duration(activity),
                RelationshipType.FF: late_finish[successor_id] - lag,
                RelationshipType.SF: late_finish[successor_id] - lag + duration(activity),
            }[dependency.type]
            finish = min(finish, bound)
        late_finish[activity_id] = finish
        late_start[activity_id] = finish - duration(activity)

    return {
        activity_id: FloatResult(
            late_start[activity_id],
            late_finish[activity_id],
            (late_finish[activity_id] - activity.effective_finish).days,
        )
        for activity_id, activity in activities.items()
        if activity_id in late_finish and not activity.is_complete
    }


def downstream_activities(snapshot: ProjectSnapshot, activity_ids: set[str]) -> list[str]:
    """Every activity that follows the given ones through the logic, in schedule order."""
    graph = _dependency_graph(snapshot)
    reached: set[str] = set()
    for activity_id in activity_ids:
        if activity_id in graph:
            reached |= nx.descendants(graph, activity_id)
    reached -= activity_ids
    starts = {
        activity.external_id: activity.effective_start or date.max
        for activity in snapshot.activities
    }
    return sorted(reached, key=lambda activity_id: (starts.get(activity_id, date.max), activity_id))
