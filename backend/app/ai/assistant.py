"""The project assistant: answers questions about the issues the engine found.

Detection stays in code. The assistant receives the engine's findings (app.ai.project_context),
answers through LLMService, and its answer must pass app.ai.guards before it is returned. Every
reply carries the issues and records it cites and the label of the model that wrote it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from app.ai.guards import check_answer
from app.ai.llm_service import Attempt, LLMService
from app.ai.project_context import ProjectData, RecordRef, build_context
from app.ai.prompts import ASSISTANT_SYSTEM, assistant_prompt

# Earlier turns are sent back so follow-up questions make sense; older ones are dropped to keep
# the prompt bounded.
MAX_HISTORY_TURNS = 8


class UnknownIssue(Exception):
    pass


class AssistantAnswer(BaseModel):
    """What the model must return. Field descriptions are part of the schema it is given."""

    answer: str = Field(description="The reply to the user, in short Markdown.")
    cited_issue_ids: list[str] = Field(
        description="The id of every issue from project_data the answer relies on."
    )
    cited_record_ids: list[str] = Field(
        description=(
            "The external_id of every activity, submittal, procurement item or drawing member "
            "the answer mentions."
        )
    )


@dataclass
class AssistantReply:
    answer: str
    issues: list[dict[str, Any]]
    records: list[RecordRef]
    model_label: str
    used_fallback: bool
    attempts: list[Attempt] = field(default_factory=list)


def ask(
    service: LLMService,
    project: ProjectData,
    question: str,
    focus_issue_id: str | None = None,
    history: Sequence[tuple[str, str]] = (),
) -> AssistantReply:
    """Answer one question. Raises UnknownIssue, or LLMError when no valid answer is available."""
    if focus_issue_id is not None and project.conflict(focus_issue_id) is None:
        raise UnknownIssue(focus_issue_id)

    context = build_context(project, focus_issue_id)

    def check(output: AssistantAnswer) -> list[str]:
        return check_answer(output.answer, output.cited_issue_ids, output.cited_record_ids, context)

    result = service.generate(
        system=ASSISTANT_SYSTEM,
        prompt=assistant_prompt(context.text, question, list(history)[-MAX_HISTORY_TURNS:]),
        output_type=AssistantAnswer,
        check=check,
    )
    output = result.output
    cited_issues = [
        conflict
        for issue_id in dict.fromkeys(output.cited_issue_ids)
        if (conflict := project.conflict(issue_id))
    ]
    return AssistantReply(
        answer=output.answer.strip(),
        issues=[
            {
                "id": conflict["id"],
                "rule_id": conflict["rule_id"],
                "type": conflict["type"],
                "severity": conflict["severity"],
                "title": conflict["title"],
            }
            for conflict in cited_issues
        ],
        records=[
            context.records[record_id] for record_id in dict.fromkeys(output.cited_record_ids)
        ],
        model_label=result.model_label,
        used_fallback=result.used_fallback,
        attempts=result.attempts,
    )
